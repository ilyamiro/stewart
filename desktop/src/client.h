#pragma once

#include "messages.h"

#include <QLocalSocket>
#include <QObject>
#include <QProcess>
#include <QTimer>
#include <QVariantList>
#include <QVariantMap>
#include <QtQml/qqmlregistration.h>

// Where Stewart keeps its state, as in utils/constants.py.
QString stateDirectory();

// The connection to Stewart (see app/server.py for the protocol). It is retried until Stewart runs; meanwhile
// `stewart --settings` (utils/offline.py) answers for it: the saved conversations are shown, and the one open here is
// the one Stewart continues with.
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
    Q_PROPERTY(QVariantList voice MEMBER m_voice NOTIFY voiceChanged) // its loudness by band, while the user speaks
    Q_PROPERTY(QVariantList stream MEMBER m_stream NOTIFY streamChanged)
    Q_PROPERTY(Messages *messages READ messages CONSTANT)
    // The settings as utils/settings.py describes them: what there is (pages, plugins, commands), the value of each by
    // its key, and what it is by default.
    Q_PROPERTY(QVariantMap settings MEMBER m_settings NOTIFY settingsChanged)
    Q_PROPERTY(QVariantMap values MEMBER m_values NOTIFY valuesChanged)
    Q_PROPERTY(QVariantMap defaults MEMBER m_defaults NOTIFY settingsChanged)
    Q_PROPERTY(bool restartNeeded MEMBER m_restartNeeded NOTIFY valuesChanged)
    Q_PROPERTY(QString settingsError MEMBER m_settingsError NOTIFY valuesChanged)

public:
    explicit Client(QObject *parent = nullptr);
    ~Client() override;

    bool connected() const { return m_socket.state() == QLocalSocket::ConnectedState; }
    Messages *messages() { return &m_messages; }

    Q_INVOKABLE void send(const QString &text);
    Q_INVOKABLE void stop();
    Q_INVOKABLE void newChat();
    Q_INVOKABLE void openChat(const QString &id);
    Q_INVOKABLE void deleteChat(const QString &id);
    Q_INVOKABLE void pinChat(const QString &id, bool pinned);
    Q_INVOKABLE void loadSettings();
    Q_INVOKABLE void setValue(const QString &key, const QVariant &value);
    Q_INVOKABLE void restartStewart();
    Q_INVOKABLE void quitStewart();

    // Runs `stewart` independently of this app, with the conversation shown; false if it is not installed.
    Q_INVOKABLE bool startStewart();
    Q_INVOKABLE void copy(const QString &text);

signals:
    void connectedChanged();
    void statusChanged();
    void chatsChanged();
    void chatChanged();
    void partialChanged();
    void voiceChanged();
    void streamChanged();
    void settingsChanged();
    void valuesChanged();
    void happened(const QVariantMap &message); // it was added or changed just now, not only loaded
    void sounded(const QVariantList &levels, double step); // how loud the sound that begins now is, every `step` seconds

private:
    void connectToStewart();
    void goOffline();
    bool isSaved(const QString &chat) const;
    void show(const QString &chat, const QVariantList &messages);
    void write(const QVariantMap &message);
    void receive(const QVariantMap &event);
    void askSettings(const QVariantMap &message);
    void askHelper(const QVariantMap &message);
    void receiveOffline(const QVariantMap &event);
    void receiveSettings(const QVariantMap &event);
    void setSettingsError(const QString &error);
    void setPartial(const QString &partial);
    void setVoice(const QVariantList &voice);
    void setStream(const QString &text);

    QLocalSocket m_socket;
    QTimer m_retry;
    bool m_offline = false; // until Stewart has opened the conversation shown here
    QVariantMap m_status;
    QVariantList m_chats;
    QString m_chat;
    QString m_partial;
    QVariantList m_voice;
    QVariantList m_stream;
    Messages m_messages;
    QProcess m_helper; // `stewart --settings`, while Stewart itself is not running
    bool m_helperClosed = false; // told to end, when Stewart connected
    QVariantMap m_settings;
    QVariantMap m_values;
    QVariantMap m_defaults;
    bool m_restartNeeded = false;
    QString m_settingsError;
};
