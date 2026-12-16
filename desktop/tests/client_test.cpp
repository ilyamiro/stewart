#include "client.h"

#include <QFile>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QTest>

using namespace Qt::StringLiterals;

// While Stewart is not running, the conversations come from `stewart --settings`: here a script that answers as it
// would (utils/offline.py, tested in tests/test_offline.py) and notes what it was asked.
static const char helper[] = R"(#!/bin/sh
while IFS= read -r line; do
  echo "$line" >> "$0.asked"
  case "$line" in
    *'"type":"chats"'*) echo '{"type":"chats","chats":[{"id":"a","title":"open files","time":2,"pinned":false},{"id":"b","title":"weather","time":1,"pinned":false}]}' ;;
    *'"open_chat"'*) echo '{"type":"chat","id":"a","messages":[{"id":"1","chat":"a","type":"user","text":"open files"}]}' ;;
    *'"pin_chat"'*) echo '{"type":"chats","chats":[{"id":"b","title":"weather","time":1,"pinned":true},{"id":"a","title":"open files","time":2,"pinned":false}]}' ;;
    *'"delete_chat"'*) echo '{"type":"chats","chats":[{"id":"b","title":"weather","time":1,"pinned":true}]}' ;;
  esac
done
)";

class ClientTest : public QObject
{
    Q_OBJECT

    QTemporaryDir m_dir;

    QStringList asked() const
    {
        QFile file(m_dir.filePath(u"stewart.asked"_s));
        if (!file.open(QIODevice::ReadOnly))
            return {};
        return QString::fromUtf8(file.readAll()).split(u'\n', Qt::SkipEmptyParts);
    }

    static QStringList ids(const Client &client)
    {
        QStringList ids;
        for (const QVariant &chat : client.property("chats").toList())
            ids << chat.toMap()[u"id"_s].toString() + (chat.toMap()[u"pinned"_s].toBool() ? u"*"_s : QString());
        return ids;
    }

private slots:
    void initTestCase()
    {
        QFile script(m_dir.filePath(u"stewart"_s));
        QVERIFY(script.open(QIODevice::WriteOnly));
        script.write(helper);
        script.close();
        QVERIFY(script.setPermissions(script.permissions() | QFile::ExeOwner));
        qputenv("PATH", (m_dir.path() + u':' + qEnvironmentVariable("PATH")).toUtf8());
        qputenv("STEWART_SOCKET", m_dir.filePath(u"none.sock"_s).toUtf8());
    }

    void savedConversations()
    {
        Client client;
        QSignalSpy chats(&client, &Client::chatsChanged);
        QVERIFY(chats.wait());
        QCOMPARE(ids(client), QStringList({u"a"_s, u"b"_s}));
        QCOMPARE(client.property("chat").toString(), QString());

        client.openChat(u"a"_s);
        QSignalSpy chat(&client, &Client::chatChanged);
        QVERIFY(chat.wait());
        QCOMPARE(client.property("chat").toString(), u"a"_s);
        QCOMPARE(client.messages()->rowCount(), 1);

        client.pinChat(u"b"_s, true);
        QVERIFY(chats.wait());
        QCOMPARE(ids(client), QStringList({u"b*"_s, u"a"_s}));

        client.deleteChat(u"a"_s);
        QCOMPARE(client.property("chat").toString(), QString()); // a new one, at once
        QCOMPARE(client.messages()->rowCount(), 0);
        QVERIFY(chats.wait());
        QCOMPARE(ids(client), QStringList({u"b*"_s}));

        QCOMPARE(asked(), QStringList({uR"({"type":"chats"})"_s, uR"({"id":"a","type":"open_chat"})"_s,
                                       uR"({"id":"b","pinned":true,"type":"pin_chat"})"_s,
                                       uR"({"id":"a","type":"delete_chat"})"_s}));
    }
};

QTEST_GUILESS_MAIN(ClientTest)
#include "client_test.moc"
