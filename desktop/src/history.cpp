#include "history.h"

#include <QDir>
#include <QFile>
#include <QHash>
#include <QJsonDocument>
#include <QJsonObject>
#include <QVariantMap>

#include <algorithm>

using namespace Qt::StringLiterals;

static constexpr int maxMessages = 200; // as many as Stewart sends
static constexpr int titleLength = 60;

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

QVariantList savedChats()
{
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
                chat = {{u"id"_s, file.completeBaseName()}, {u"title"_s, title}};
            }
            chat[u"time"_s] = message.value(u"time"_s);
        }
        if (!chat.isEmpty())
            chats << chat;
    }
    std::ranges::sort(chats, std::ranges::greater(),
                      [](const QVariantMap &chat) { return chat.value(u"time"_s).toDouble(); });
    return QVariantList(chats.cbegin(), chats.cend());
}

QVariantList savedMessages(const QString &chat)
{
    const QList<QVariantMap> messages = load(chat);
    return QVariantList(messages.cend() - std::min<qsizetype>(messages.size(), maxMessages), messages.cend());
}
