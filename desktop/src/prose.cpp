#include "prose.h"

#include <QTextBlock>
#include <QTextCursor>
#include <QTextDocument>
#include <QTextList>
#include <QTextTable>

void ProseStyle::apply()
{
    if (m_applying)
        return;
    m_applying = true;

    QTextDocument *document = m_document->textDocument();
    QTextCursor edit(document);
    edit.beginEditBlock();
    for (QTextFrame *frame : document->rootFrame()->childFrames()) {
        if (auto *table = qobject_cast<QTextTable *>(frame)) {
            QTextTableFormat format = table->format();
            format.setBorder(0);
            format.setCellSpacing(0);
            format.setCellPadding(8);
            format.setLeftMargin(-8); // the text of the cells in line with the prose
            format.setBottomMargin(4);
            table->setFormat(format);
        }
    }
    for (QTextBlock block = document->begin(); block.isValid(); block = block.next()) {
        const bool item = block.textList() != nullptr;
        const bool itemFollows = block.next().isValid() && block.next().textList() != nullptr;
        QTextBlockFormat format;
        format.setLineHeight(135, QTextBlockFormat::ProportionalHeight);
        format.setTopMargin(block == document->begin() ? 0 : block.blockFormat().headingLevel() ? 10 : 0);
        edit.setPosition(block.position());
        format.setBottomMargin(!block.next().isValid() || edit.currentTable() ? 0 : item && itemFollows ? 4 : 10);
        edit.mergeBlockFormat(format);

        for (auto it = block.begin(); !it.atEnd(); ++it) {
            const QTextFragment fragment = it.fragment();
            QTextCharFormat style;
            if (fragment.charFormat().isAnchor())
                style.setForeground(m_linkColor);
            if (fragment.charFormat().fontFixedPitch()) {
                style.setFontFamilies({m_codeFont});
                style.setBackground(m_codeBackground);
            }
            if (style.isEmpty())
                continue;
            edit.setPosition(fragment.position());
            edit.setPosition(fragment.position() + fragment.length(), QTextCursor::KeepAnchor);
            edit.mergeCharFormat(style);
        }
    }
    edit.endEditBlock();
    m_applying = false;
}
