#include "history.h"

#include <QDir>
#include <QFile>
#include <QHash>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>
#include <QVariantMap>

#include <algorithm>

using namespace Qt::StringLiterals;

static constexpr int maxMessages = 200; // as many as Stewart sends
static constexpr int titleLength = 60;
static constexpr auto pinnedFile = "pinned.json"_L1; // the ids of the pinned conversations

QString stateDirectory()
{
    const QString state = qEnvironmentVariable("XDG_STATE_HOME", QDir::homePath() + "/.local/state"_L1);
    return qEnvironmentVariable("STEWART_STATE_DIR", state + "/stewart"_L1);
}

static QDir directory()
{
    return QDir(stateDirectory() + "/conversations"_L1);
}

// One message per line; a later line with the same id replaces the earlier one.
static QList<QVariantMap> load(const QString &chat)
{
    QList<QVariantMap> messages;
    QHash<QString, qsizetype> rows;
    QFile file(directory().filePath(chat + ".jsonl"_L1));
    if (!file.open(QIODevice::ReadOnly))
        return messages;
    while (!file.atEnd()) {
        QVariantMap message = QJsonDocument::fromJson(file.readLine()).object().toVariantMap();
        if (message.isEmpty())
            continue; // cut off when Stewart was killed
        if (message.value(u"state"_s) == "running"_L1)
            message[u"state"_s] = u"stopped"_s;
        const QString id = message.value(u"id"_s).toString();
        if (const auto row = rows.constFind(id); row != rows.cend()) {
            messages[*row] = message;
        } else {
            rows.insert(id, messages.size());
            messages << message;
        }
    }
    return messages;
}

static QStringList pinnedChats()
{
    QFile file(directory().filePath(pinnedFile));
    if (!file.open(QIODevice::ReadOnly))
        return {};
    return QVariant(QJsonDocument::fromJson(file.readAll()).array().toVariantList()).toStringList();
}

// As api/conversations.py writes it: no file when nothing is pinned.
static void writePinned(const QStringList &pinned)
{
    if (pinned.isEmpty()) {
        QFile::remove(directory().filePath(pinnedFile));
        return;
    }
    QSaveFile file(directory().filePath(pinnedFile));
    if (file.open(QIODevice::WriteOnly)) {
        file.write(QJsonDocument(QJsonArray::fromStringList(pinned)).toJson(QJsonDocument::Compact));
        file.commit();
    }
}

QVariantList savedChats()
{
    const QStringList pinned = pinnedChats();
    QList<QVariantMap> chats;
    for (const QFileInfo &file : directory().entryInfoList({u"*.jsonl"_s}, QDir::Files)) {
        QVariantMap chat;
        for (const QVariantMap &message : load(file.completeBaseName())) {
            if (message.value(u"type"_s) != "user"_L1)
                continue;
            if (chat.isEmpty()) {
                QString title = message.value(u"text"_s).toString().simplified();
                if (title.size() > titleLength)
                    title = title.left(titleLength).trimmed() + u'…';
                chat = {{u"id"_s, file.completeBaseName()}, {u"title"_s, title},
                        {u"pinned"_s, pinned.contains(file.completeBaseName())}};
            }
            chat[u"time"_s] = message.value(u"time"_s);
        }
        if (!chat.isEmpty())
            chats << chat;
    }
    std::ranges::sort(chats, std::ranges::greater(), [](const QVariantMap &chat) {
        return std::pair(chat.value(u"pinned"_s).toBool(), chat.value(u"time"_s).toDouble());
    });
    return QVariantList(chats.cbegin(), chats.cend());
}

void pinSavedChat(const QString &chat, bool pinned)
{
    QStringList chats = pinnedChats();
    if (chats.contains(chat) == pinned || !directory().exists(chat + ".jsonl"_L1))
        return;
    chats.removeAll(chat);
    if (pinned)
        chats << chat;
    writePinned(chats);
}

void deleteSavedChat(const QString &chat)
{
    if (chat.contains(u'/') || chat.startsWith(u'.'))
        return;
    directory().remove(chat + ".jsonl"_L1);
    QStringList chats = pinnedChats();
    if (chats.removeAll(chat))
        writePinned(chats);
}

QVariantList savedMessages(const QString &chat)
{
    const QList<QVariantMap> messages = load(chat);
    return QVariantList(messages.cend() - std::min<qsizetype>(messages.size(), maxMessages), messages.cend());
}
