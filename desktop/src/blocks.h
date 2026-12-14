#pragma once

#include <QString>
#include <QVariantList>

// Splits a markdown message into the blocks the app shows: {code: false, text} for prose, which Qt renders as
// markdown, and {code: true, language, text} for fenced code. A fence still open (the answer is being written)
// counts as code up to the end.
QVariantList splitBlocks(const QString &markdown);
