#include "client.h"

#include "blocks.h"

#include <QClipboard>
#include <QDir>
#include <QGuiApplication>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>

using namespace Qt::StringLiterals;

static QString socketPath()
{
    const QString path = qEnvironmentVariable("STEWART_SOCKET");
    if (!path.isEmpty())
        return path;
    const QString state = qEnvironmentVariable("XDG_STATE_HOME", QDir::homePath() + "/.local/state"_L1);
    const QString stewart = qEnvironmentVariable("STEWART_STATE_DIR", state + "/stewart"_L1);
    return qEnvironmentVariable("XDG_RUNTIME_DIR", stewart) + "/stewart.sock"_L1;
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
            setStream({});
            m_status.clear();
            emit statusChanged();
            m_retry.start();
        }
        emit connectedChanged();
    });
    connect(&m_socket, &QLocalSocket::readyRead, this, [this] {
        while (m_socket.canReadLine())
            receive(QJsonDocument::fromJson(m_socket.readLine()).object().toVariantMap());
    });
    connectToStewart();
}

void Client::connectToStewart()
{
    m_socket.connectToServer(socketPath());
    // Failing at once, without a state change in between, is not signalled.
    if (m_socket.state() == QLocalSocket::UnconnectedState)
        m_retry.start();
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
        setStream({});
        m_messages.reset(event.value(u"messages"_s).toList());
        m_chat = event.value(u"id"_s).toString();
        emit chatChanged();
    } else if (type == "message"_L1) {
        const QVariantMap message = event.value(u"message"_s).toMap();
        if (message.value(u"type"_s) == "assistant"_L1)
            setStream({});
        m_messages.put(message);
    } else if (type == "partial"_L1) {
        setPartial(event.value(u"text"_s).toString());
    } else if (type == "stream"_L1) {
        setStream(event.value(u"text"_s).toString());
    }
}

void Client::setPartial(const QString &partial)
{
    if (partial != m_partial) {
        m_partial = partial;
        emit partialChanged();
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
    write({{u"type"_s, u"new_chat"_s}});
}

void Client::openChat(const QString &id)
{
    write({{u"type"_s, u"open_chat"_s}, {u"id"_s, id}});
}

void Client::deleteChat(const QString &id)
{
    write({{u"type"_s, u"delete_chat"_s}, {u"id"_s, id}});
}

void Client::setModel(const QString &model)
{
    write({{u"type"_s, u"set_model"_s}, {u"model"_s, model}});
}

bool Client::startStewart()
{
    return QProcess::startDetached(u"stewart"_s, {});
}

void Client::copy(const QString &text)
{
    QGuiApplication::clipboard()->setText(text);
}
