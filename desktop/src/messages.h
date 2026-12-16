#pragma once

#include <QAbstractListModel>
#include <QList>
#include <QVariantMap>
#include <QtQml/qqmlregistration.h>

// The messages of the open conversation, as Stewart sends them (see utils/conversations.py).
class Messages : public QAbstractListModel
{
    Q_OBJECT
    QML_ELEMENT
    QML_UNCREATABLE("Use Client.messages")
    Q_PROPERTY(int count READ rowCount NOTIFY countChanged)

public:
    enum Role { Type = Qt::UserRole, Text, Blocks, Name, Title, Input, Output, State, Parts };

    using QAbstractListModel::QAbstractListModel;

    int rowCount(const QModelIndex &parent = {}) const override;
    QVariant data(const QModelIndex &index, int role) const override;
    QHash<int, QByteArray> roleNames() const override;

    void reset(const QVariantList &messages);
    // Adds the message, or replaces the one with its id.
    void put(const QVariantMap &message);
    // Nothing is running any more: Stewart has ended, perhaps by the last command itself.
    void stopRunning();

signals:
    void countChanged();

private:
    QList<QVariantMap> m_messages;
};
