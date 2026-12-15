#pragma once

#include <QString>
#include <QVariantList>

// The conversations Stewart keeps on disk, to show them while it is not running. api/conversations.py writes them.

// Where Stewart keeps its state, as in utils/constants.py.
QString stateDirectory();

// The conversations as {id, title, time, pinned}: the pinned ones first, each the latest first.
QVariantList savedChats();

// Pins a conversation or unpins it.
void pinSavedChat(const QString &chat, bool pinned);

// Deletes a conversation for good.
void deleteSavedChat(const QString &chat);

// The last messages of a conversation.
QVariantList savedMessages(const QString &chat);
