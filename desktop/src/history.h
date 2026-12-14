#pragma once

#include <QString>
#include <QVariantList>

// The conversations Stewart keeps on disk, to show them while it is not running. api/conversations.py writes them.

// Where Stewart keeps its state, as in utils/constants.py.
QString stateDirectory();

// The conversations as {id, title, time}, the latest first.
QVariantList savedChats();

// The last messages of a conversation.
QVariantList savedMessages(const QString &chat);
