#include "history.h"

#include <QDir>
#include <QFile>
#include <QTemporaryDir>
#include <QTest>
#include <QVariantMap>

using namespace Qt::StringLiterals;

class HistoryTest : public QObject
{
    Q_OBJECT

    QTemporaryDir m_state;

    // `lines` with ' for ".
    void write(const QString &chat, QByteArray lines)
    {
        QFile file(m_state.filePath("conversations/" + chat + ".jsonl"));
        QVERIFY(file.open(QIODevice::WriteOnly));
        file.write(lines.replace('\'', '"'));
    }

private slots:
    void initTestCase() { qputenv("STEWART_STATE_DIR", m_state.path().toUtf8()); }

    void none()
    {
        QVERIFY(savedChats().isEmpty());
        QVERIFY(savedMessages(u"missing"_s).isEmpty());
    }

    void chats()
    {
        QVERIFY(QDir(m_state.path()).mkpath(u"conversations"_s));
        write(u"old"_s, "{'id':'1','type':'assistant','text':'hello','time':1}\n"
            "{'id':'2','type':'user','text':'открой  файлы','time':2.5}\n"
            "{'id':'3','type':'user','text':'b','time':4.5}\n");
        write(u"late"_s, "{'id':'1','type':'user','text':'" + QByteArray(70, 'x') + "','time':9.5}");
        write(u"unasked"_s, "{'id':'1','type':'assistant','text':'hello','time':10}");

        const QVariantList chats = savedChats();
        QCOMPARE(chats.size(), 2);
        QCOMPARE(chats[0].toMap()["id"], u"late"_s);
        QCOMPARE(chats[0].toMap()["title"], QString(60, u'x') + u'…');
        QCOMPARE(chats[1].toMap()["title"], u"открой файлы"_s);
        QCOMPARE(chats[1].toMap()["time"], 4.5);
    }

    void pinAndDelete()
    {
        pinSavedChat(u"old"_s, true);
        pinSavedChat(u"missing"_s, true);
        QVariantList chats = savedChats();
        QCOMPARE(chats[0].toMap()["id"], u"old"_s);
        QCOMPARE(chats[0].toMap()["pinned"], true);
        QCOMPARE(chats[1].toMap()["pinned"], false);

        pinSavedChat(u"old"_s, false);
        QCOMPARE(savedChats()[0].toMap()["id"], u"late"_s);

        pinSavedChat(u"late"_s, true);
        deleteSavedChat(u"../late"_s);
        deleteSavedChat(u"late"_s);
        chats = savedChats();
        QCOMPARE(chats.size(), 1);
        QCOMPARE(chats[0].toMap()["id"], u"old"_s);
        QVERIFY(!QFile::exists(m_state.filePath(u"conversations/pinned.json"_s)));
    }

    void messages()
    {
        write(u"chat"_s, "{'id':'1','type':'tool','state':'running'}\n"
            "{'id':'2','type':'tool','state':'running'}\n"
            "{'id':'1','type':'tool','state':'done'}\n"
            "{'id':'3','ty");
        const QVariantList messages = savedMessages(u"chat"_s);
        QCOMPARE(messages.size(), 2);
        QCOMPARE(messages[0].toMap()["state"], u"done"_s);
        QCOMPARE(messages[1].toMap()["state"], u"stopped"_s);
    }

    void lastMessages()
    {
        QByteArray lines;
        for (int i = 0; i < 250; ++i)
            lines += "{'id':'" + QByteArray::number(i) + "'}\n";
        write(u"long"_s, lines);
        const QVariantList messages = savedMessages(u"long"_s);
        QCOMPARE(messages.size(), 200);
        QCOMPARE(messages.last().toMap()["id"], u"249"_s);
    }
};

QTEST_GUILESS_MAIN(HistoryTest)
#include "history_test.moc"
