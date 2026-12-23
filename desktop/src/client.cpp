#include "client.h"

#include "blocks.h"

#include <QClipboard>
#include <QDir>
#include <QGuiApplication>
#include <QJsonDocument>
#include <QJsonObject>

#include <algorithm>

using namespace Qt::StringLiterals;

QString stateDirectory()
{
    const QString state = qEnvironmentVariable("XDG_STATE_HOME", QDir::homePath() + "/.local/state"_L1);
    return qEnvironmentVariable("STEWART_STATE_DIR", state + "/stewart"_L1);
}

static QString socketPath()
{
    const QString path = qEnvironmentVariable("STEWART_SOCKET");
    if (!path.isEmpty())
        return path;
    return qEnvironmentVariable("XDG_RUNTIME_DIR", stateDirectory()) + "/stewart.sock"_L1;
}

Client::Client(QObject *parent)
    : QObject(parent)
{
    m_retry.setInterval(1000);
    m_retry.setSingleShot(true);
    connect(&m_retry, &QTimer::timeout, this, &Client::connectToStewart);

    connect(&m_socket, &QLocalSocket::stateChanged, this, [this](QLocalSocket::LocalSocketState state) {
        if (state == QLocalSocket::UnconnectedState) {
            setPartial({});
            setVoice({});
            setStream({});
            m_messages.stopRunning();
            m_status.clear();
            emit statusChanged();
            goOffline();
        }
    });
    // Not from stateChanged: it also comes for every attempt, and before anything can be written.
    connect(&m_socket, &QLocalSocket::connected, this, [this] {
        m_helper.closeWriteChannel(); // it ends by itself
        m_helperClosed = true;
        emit connectedChanged();
    });
    connect(&m_socket, &QLocalSocket::disconnected, this, &Client::connectedChanged);
    connect(&m_socket, &QLocalSocket::readyRead, this, [this] {
        while (m_socket.canReadLine())
            receive(QJsonDocument::fromJson(m_socket.readLine()).object().toVariantMap());
    });

    m_helper.setProgram(u"stewart"_s);
    m_helper.setArguments({u"--settings"_s});
    m_helper.setStandardErrorFile(QProcess::nullDevice());
    connect(&m_helper, &QProcess::readyReadStandardOutput, this, [this] {
        while (m_helper.canReadLine())
            receiveOffline(QJsonDocument::fromJson(m_helper.readLine()).object().toVariantMap());
    });
    connect(&m_helper, &QProcess::errorOccurred, this, [this](QProcess::ProcessError error) {
        if (error == QProcess::FailedToStart)
            setSettingsError(u"The stewart command was not found."_s);
    });
    connectToStewart();
}

Client::~Client()
{
    m_socket.disconnect(this);
    m_helper.disconnect(this);
    m_helper.closeWriteChannel();
    m_helper.waitForFinished(1000);
}

void Client::connectToStewart()
{
    m_socket.connectToServer(socketPath());
    // Failing at once, without a state change in between, is not signalled.
    if (m_socket.state() == QLocalSocket::UnconnectedState)
        goOffline();
}

void Client::goOffline()
{
    m_retry.start();
    if (m_offline)
        return;
    m_offline = true;
    askHelper({{u"type"_s, u"chats"_s}});
}

bool Client::isSaved(const QString &chat) const
{
    return std::ranges::any_of(m_chats, [&](const QVariant &saved) { return saved.toMap().value(u"id"_s) == chat; });
}

void Client::show(const QString &chat, const QVariantList &messages)
{
    setStream({});
    m_messages.reset(messages);
    m_chat = chat;
    emit chatChanged();
}

void Client::receive(const QVariantMap &event)
{
    const QString type = event.value(u"type"_s).toString();
    if (type == "status"_L1) {
        m_status = event;
        emit statusChanged();
    } else if (type == "chats"_L1) {
        m_chats = event.value(u"chats"_s).toList();
        emit chatsChanged();
    } else if (type == "chat"_L1) {
        const QString chat = event.value(u"id"_s).toString();
        if (m_offline) {
            // Stewart was started without knowing what is shown here: it changes over, not the window.
            m_offline = false;
            if (chat != m_chat && isSaved(m_chat))
                return openChat(m_chat);
            if (chat != m_chat && isSaved(chat))
                return newChat();
        }
        show(chat, event.value(u"messages"_s).toList());
    } else if (type == "message"_L1) {
        const QVariantMap message = event.value(u"message"_s).toMap();
        if (message.value(u"chat"_s) != m_chat)
            return; // of the conversation Stewart is about to leave
        if (message.value(u"type"_s) == "assistant"_L1)
            setStream({});
        m_messages.put(message);
        emit happened(message);
    } else if (type == "partial"_L1) {
        setPartial(event.value(u"text"_s).toString());
    } else if (type == "voice"_L1) {
        setVoice(event.value(u"bands"_s).toList());
    } else if (type == "loudness"_L1) {
        emit sounded(event.value(u"levels"_s).toList(), event.value(u"step"_s).toDouble());
    } else if (type == "stream"_L1) {
        if (event.value(u"chat"_s) == m_chat) // not of a conversation left while the agent works on it
            setStream(event.value(u"text"_s).toString());
    } else if (type == "settings"_L1) {
        receiveSettings(event);
    }
}

void Client::receiveOffline(const QVariantMap &event)
{
    const QString type = event.value(u"type"_s).toString();
    if (type == "settings"_L1) {
        receiveSettings(event);
    } else if (connected()) {
        return; // asked before Stewart was started, which tells its own
    } else if (type == "chats"_L1) {
        m_chats = event.value(u"chats"_s).toList();
        emit chatsChanged();
    } else if (type == "chat"_L1) {
        show(event.value(u"id"_s).toString(), event.value(u"messages"_s).toList());
    }
}

void Client::receiveSettings(const QVariantMap &event)
{
    if (event.contains(u"pages"_s)) {
        QVariantMap settings;
        for (const QString &part : {u"pages"_s, u"plugins"_s, u"commands"_s})
            settings[part] = event.value(part);
        m_values = event.value(u"values"_s).toMap();
        const QVariantMap defaults = event.value(u"defaults"_s).toMap();
        if (settings != m_settings || defaults != m_defaults) { // seldom: it has the whole window built again
            m_settings = settings;
            m_defaults = defaults;
            emit settingsChanged();
        }
        m_restartNeeded = event.value(u"restart"_s).toBool();
    }
    // Also with the same values, so that a control goes back to them after a change that was refused.
    m_settingsError = event.value(u"error"_s).toString();
    emit valuesChanged();
}

void Client::setSettingsError(const QString &error)
{
    m_settingsError = error;
    emit valuesChanged();
}

void Client::askSettings(const QVariantMap &message)
{
    if (connected())
        return write(message);
    askHelper(message);
}

void Client::askHelper(const QVariantMap &message)
{
    if (m_helperClosed && m_helper.state() != QProcess::NotRunning)
        m_helper.waitForFinished(1000); // Stewart has just stopped again: what it was asked last is done first
    if (m_helper.state() == QProcess::NotRunning) {
        m_helper.start();
        m_helperClosed = false;
    }
    m_helper.write(QJsonDocument(QJsonObject::fromVariantMap(message)).toJson(QJsonDocument::Compact) + '\n');
}

void Client::setPartial(const QString &partial)
{
    if (partial != m_partial) {
        m_partial = partial;
        emit partialChanged();
    }
}

void Client::setVoice(const QVariantList &voice)
{
    if (voice != m_voice) {
        m_voice = voice;
        emit voiceChanged();
    }
}

void Client::setStream(const QString &text)
{
    const QVariantList blocks = splitBlocks(text);
    if (blocks != m_stream) {
        m_stream = blocks;
        emit streamChanged();
    }
}

void Client::write(const QVariantMap &message)
{
    if (connected())
        m_socket.write(QJsonDocument(QJsonObject::fromVariantMap(message)).toJson(QJsonDocument::Compact) + '\n');
}

void Client::send(const QString &text)
{
    write({{u"type"_s, u"send"_s}, {u"text"_s, text}});
}

void Client::stop()
{
    write({{u"type"_s, u"stop"_s}});
}

void Client::newChat()
{
    if (connected())
        write({{u"type"_s, u"new_chat"_s}});
    else
        show({}, {});
}

void Client::openChat(const QString &id)
{
    if (connected())
        write({{u"type"_s, u"open_chat"_s}, {u"id"_s, id}});
    else
        askHelper({{u"type"_s, u"open_chat"_s}, {u"id"_s, id}});
}

void Client::deleteChat(const QString &id)
{
    if (connected())
        return write({{u"type"_s, u"delete_chat"_s}, {u"id"_s, id}});
    askHelper({{u"type"_s, u"delete_chat"_s}, {u"id"_s, id}});
    if (id == m_chat)
        show({}, {});
}

void Client::pinChat(const QString &id, bool pinned)
{
    if (connected())
        return write({{u"type"_s, u"pin_chat"_s}, {u"id"_s, id}, {u"pinned"_s, pinned}});
    askHelper({{u"type"_s, u"pin_chat"_s}, {u"id"_s, id}, {u"pinned"_s, pinned}});
}

void Client::loadSettings()
{
    askSettings({{u"type"_s, u"settings"_s}});
}

void Client::setValue(const QString &key, const QVariant &value)
{
    askSettings({{u"type"_s, u"set"_s}, {u"key"_s, key}, {u"value"_s, value}});
}

void Client::restartStewart()
{
    write({{u"type"_s, u"restart"_s}});
}

void Client::quitStewart()
{
    write({{u"type"_s, u"quit"_s}});
}

bool Client::startStewart()
{
    QProcess stewart;
    QProcessEnvironment environment = QProcessEnvironment::systemEnvironment();
    environment.insert(u"STEWART_CHAT"_s, isSaved(m_chat) ? m_chat : u"new"_s);
    stewart.setProcessEnvironment(environment);
    stewart.setProgram(u"stewart"_s);
    return stewart.startDetached();
}

void Client::copy(const QString &text)
{
    QGuiApplication::clipboard()->setText(text);
}
