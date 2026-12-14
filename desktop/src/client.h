#pragma once

#include "messages.h"

#include <QLocalSocket>
#include <QObject>
#include <QTimer>
#include <QVariantList>
#include <QVariantMap>
#include <QtQml/qqmlregistration.h>

// The connection to Stewart (see app/server.py for the protocol). It is retried until Stewart runs; meanwhile the saved
// conversations are shown, and the one open here is the one Stewart continues with.
class Client : public QObject
{
    Q_OBJECT
    QML_ELEMENT
    QML_SINGLETON
    Q_PROPERTY(bool connected READ connected NOTIFY connectedChanged)
    Q_PROPERTY(QVariantMap status MEMBER m_status NOTIFY statusChanged)
    Q_PROPERTY(QVariantList chats MEMBER m_chats NOTIFY chatsChanged)
    Q_PROPERTY(QString chat MEMBER m_chat NOTIFY chatChanged) // empty for a new one while Stewart is not running
    Q_PROPERTY(QString partial MEMBER m_partial NOTIFY partialChanged)
    Q_PROPERTY(QVariantList stream MEMBER m_stream NOTIFY streamChanged)
    Q_PROPERTY(Messages *messages READ messages CONSTANT)

public:
    explicit Client(QObject *parent = nullptr);

    bool connected() const { return m_socket.state() == QLocalSocket::ConnectedState; }
    Messages *messages() { return &m_messages; }

    Q_INVOKABLE void send(const QString &text);
    Q_INVOKABLE void stop();
    Q_INVOKABLE void newChat();
    Q_INVOKABLE void openChat(const QString &id);
    Q_INVOKABLE void deleteChat(const QString &id);
    Q_INVOKABLE void setModel(const QString &model);

    // Runs `stewart` independently of this app, with the conversation shown; false if it is not installed.
    Q_INVOKABLE bool startStewart();
    Q_INVOKABLE void copy(const QString &text);

signals:
    void connectedChanged();
    void statusChanged();
    void chatsChanged();
    void chatChanged();
    void partialChanged();
    void streamChanged();

private:
    void connectToStewart();
    void goOffline();
    bool isSaved(const QString &chat) const;
    void show(const QString &chat, const QVariantList &messages);
    void write(const QVariantMap &message);
    void receive(const QVariantMap &event);
    void setPartial(const QString &partial);
    void setStream(const QString &text);

    QLocalSocket m_socket;
    QTimer m_retry;
    bool m_offline = false; // until Stewart has opened the conversation shown here
    QVariantMap m_status;
    QVariantList m_chats;
    QString m_chat;
    QString m_partial;
    QVariantList m_stream;
    Messages m_messages;
};
