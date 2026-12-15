#pragma once

#include <QLocalServer>
#include <QObject>
#include <QString>
#include <QSystemTrayIcon>
#include <QtQml/qqmlregistration.h>

class QAction;
class QMenu;

// System tray icon and single-instance activation for Stewart's desktop app.
class Tray : public QObject
{
    Q_OBJECT
    QML_ELEMENT
    QML_SINGLETON
    Q_PROPERTY(bool available READ available CONSTANT)
    Q_PROPERTY(bool visible READ visible WRITE setVisible NOTIFY visibleChanged)
    Q_PROPERTY(bool windowVisible READ windowVisible WRITE setWindowVisible NOTIFY windowVisibleChanged)
    Q_PROPERTY(QString statusText READ statusText WRITE setStatusText NOTIFY statusTextChanged)

public:
    explicit Tray(QObject *parent = nullptr);
    ~Tray() override;

    // Sends "show" to an already-running instance and returns true if one answered.
    static bool activateExisting();
    static QString instanceSocketPath();

    bool available() const { return m_available; }

    bool visible() const { return m_visible; }
    void setVisible(bool visible);

    bool windowVisible() const { return m_windowVisible; }
    void setWindowVisible(bool visible);

    QString statusText() const { return m_statusText; }
    void setStatusText(const QString &text);

    Q_INVOKABLE void quit();

signals:
    void visibleChanged();
    void windowVisibleChanged();
    void statusTextChanged();
    void toggleRequested();
    void showRequested();
    void hideRequested();
    void settingsRequested();
    void newChatRequested();
    void quitRequested();

private:
    void startInstanceServer();
    void updateToggleAction();

    bool m_available = false;
    bool m_visible = false;
    bool m_windowVisible = true;
    QString m_statusText;
    QSystemTrayIcon *m_icon = nullptr;
    QMenu *m_menu = nullptr;
    QAction *m_toggleAction = nullptr;
    QLocalServer m_instanceServer;
};
