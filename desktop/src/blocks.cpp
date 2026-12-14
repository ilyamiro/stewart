#include "blocks.h"

#include <QRegularExpression>
#include <QStringList>
#include <QVariantMap>

using namespace Qt::StringLiterals;

// Qt's markdown renders HTML and loads images, remote ones too. Messages quote file names, command output and
// tags ("<name>"), so outside of `code` both are shown as they were written.
static QString withoutHtml(const QString &prose)
{
    static const QRegularExpression codeOrSpecial(u"(`+)(?!`).*?(?<!`)\\1(?!`)|<|!\\["_s,
                                                  QRegularExpression::DotMatchesEverythingOption);
    QString result;
    qsizetype end = 0;
    for (auto it = codeOrSpecial.globalMatch(prose); it.hasNext();) {
        const auto match = it.next();
        result += QStringView(prose).mid(end, match.capturedStart() - end);
        if (match.captured() == "<"_L1)
            result += "&lt;"_L1;
        else if (match.captured() == "!["_L1)
            result += "!\\["_L1;
        else
            result += match.captured();
        end = match.capturedEnd();
    }
    return result + QStringView(prose).mid(end);
}

QVariantList splitBlocks(const QString &markdown)
{
    static const QRegularExpression fence(u"^\\s*(`{3,}|~{3,})\\s*([^\\s`]*)[^`]*$"_s);
    QVariantList blocks;
    QStringList lines;
    QString open; // the fence that began the code being read
    QString language;

    const auto finish = [&](bool code) {
        const QString text = lines.join(u'\n');
        lines.clear();
        if (code)
            blocks << QVariantMap{{u"code"_s, true}, {u"language"_s, language}, {u"text"_s, text}};
        else if (!text.trimmed().isEmpty())
            blocks << QVariantMap{{u"code"_s, false}, {u"text"_s, withoutHtml(text.trimmed())}};
    };

    for (const QString &line : markdown.split(u'\n')) {
        const auto match = fence.match(line);
        if (open.isEmpty() && match.hasMatch()) {
            finish(false);
            open = match.captured(1);
            language = match.captured(2);
        } else if (!open.isEmpty() && match.hasMatch() && match.captured(2).isEmpty()
                   && match.captured(1).startsWith(open)) {
            finish(true);
            open.clear();
        } else {
            lines << line;
        }
    }
    finish(!open.isEmpty());
    return blocks;
}
