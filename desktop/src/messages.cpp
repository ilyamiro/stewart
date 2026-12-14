#include "messages.h"

#include "blocks.h"

using namespace Qt::StringLiterals;

int Messages::rowCount(const QModelIndex &parent) const
{
    return parent.isValid() ? 0 : m_messages.size();
}

QHash<int, QByteArray> Messages::roleNames() const
{
    return {{Type, "type"}, {Text, "text"}, {Blocks, "blocks"}, {Name, "name"},
            {Title, "title"}, {Input, "input"}, {Output, "output"}, {State, "state"}, {Parts, "parts"}};
}

QVariant Messages::data(const QModelIndex &index, int role) const
{
    if (!checkIndex(index, CheckIndexOption::IndexIsValid))
        return {};
    const QVariantMap &message = m_messages.at(index.row());
    if (role == Blocks)
        return splitBlocks(message.value(u"text"_s).toString());
    if (role == Parts)
        return message.value(u"parts"_s).toList();
    // A string even when the message has no such field: that is what the delegates' properties take.
    return message.value(QString::fromLatin1(roleNames().value(role))).toString();
}

void Messages::reset(const QVariantList &messages)
{
    beginResetModel();
    m_messages.clear();
    for (const QVariant &message : messages)
        m_messages << message.toMap();
    endResetModel();
    emit countChanged();
}

void Messages::put(const QVariantMap &message)
{
    const QVariant id = message.value(u"id"_s);
    for (qsizetype row = m_messages.size() - 1; row >= 0; --row) {
        if (m_messages.at(row).value(u"id"_s) == id) {
            m_messages[row] = message;
            emit dataChanged(index(row), index(row));
            return;
        }
    }
    beginInsertRows({}, m_messages.size(), m_messages.size());
    m_messages << message;
    endInsertRows();
    emit countChanged();
}

void Messages::stopRunning()
{
    for (qsizetype row = 0; row < m_messages.size(); ++row) {
        QVariant &state = m_messages[row][u"state"_s];
        if (state == "running"_L1) {
            state = u"stopped"_s;
            emit dataChanged(index(row), index(row));
        }
    }
}
