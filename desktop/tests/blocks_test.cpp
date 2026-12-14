#include "blocks.h"

#include <QTest>
#include <QVariantMap>

using namespace Qt::StringLiterals;

class BlocksTest : public QObject
{
    Q_OBJECT

    static QString describe(const QString &markdown)
    {
        QStringList result;
        for (const QVariant &value : splitBlocks(markdown)) {
            const QVariantMap block = value.toMap();
            result << (block["code"].toBool() ? "code(" + block["language"].toString() + ")" : u"prose"_s) + ":"
                          + block["text"].toString();
        }
        return result.join("|");
    }

private slots:
    void blocks_data()
    {
        QTest::addColumn<QString>("markdown");
        QTest::addColumn<QString>("expected");
        QTest::newRow("empty") << u""_s << u""_s;
        QTest::newRow("prose") << u"Готово, *сэр*."_s << u"prose:Готово, *сэр*."_s;
        QTest::newRow("code") << u"a\n```python\nx = 1\n\ny = 2\n```\nb"_s << u"prose:a|code(python):x = 1\n\ny = 2|prose:b"_s;
        QTest::newRow("still written") << u"a\n```sh\nls"_s << u"prose:a|code(sh):ls"_s;
        QTest::newRow("nested") << u"````md\n```\nx\n```\n````"_s << u"code(md):```\nx\n```"_s;
        QTest::newRow("inline fence") << u"```x``` y"_s << u"prose:```x``` y"_s;
        QTest::newRow("html") << u"a <img src='http://x'> `<b>` <c>"_s
                              << u"prose:a &lt;img src='http://x'> `<b>` &lt;c>"_s;
        QTest::newRow("image") << u"![a](http://x)"_s << u"prose:!\\[a](http://x)"_s;
    }

    void blocks()
    {
        QFETCH(QString, markdown);
        QTEST(describe(markdown), "expected");
    }
};

QTEST_APPLESS_MAIN(BlocksTest)
#include "blocks_test.moc"
