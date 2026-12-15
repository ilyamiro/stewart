#include "tray.h"

#include "history.h"

#include <QAction>
#include <QCoreApplication>
#include <QCryptographicHash>
#include <QIcon>
#include <QLocalSocket>
#include <QMenu>

using namespace Qt::StringLiterals;

QString Tray::instanceSocketPath()
{
    const QString custom = qEnvironmentVariable("STEWART_SOCKET");
    const QString dir = qEnvironmentVariable("XDG_RUNTIME_DIR", stateDirectory());
    if (!custom.isEmpty()) {
        const QByteArray hash = QCryptographicHash::hash(custom.toUtf8(), QCryptographicHash::Sha256).toHex().left(12);
        return dir + "/stewart-desktop-"_L1 + QString::fromLatin1(hash) + ".sock"_L1;
    }
    return dir + "/stewart-desktop.sock"_L1;
}

bool Tray::activateExisting()
{
    QLocalSocket socket;
    socket.connectToServer(instanceSocketPath());
    if (!socket.waitForConnected(150))
        return false;
    socket.write("show\n");
    socket.waitForBytesWritten(150);
    socket.disconnectFromServer();
    return true;
}

Tray::Tray(QObject *parent)
    : QObject(parent)
    , m_available(QSystemTrayIcon::isSystemTrayAvailable())
{
    startInstanceServer();

    if (!m_available)
        return;

    m_icon = new QSystemTrayIcon(QIcon(u":/qt/qml/Stewart/stewart.png"_s), this);
    m_icon->setToolTip(u"Stewart"_s);

    m_menu = new QMenu;
    m_toggleAction = m_menu->addAction(u"Hide Stewart"_s, this, [this] {
        if (m_windowVisible)
            emit hideRequested();
        else
            emit showRequested();
    });
    m_menu->addAction(u"New chat"_s, this, &Tray::newChatRequested);
    m_menu->addAction(u"Settings"_s, this, &Tray::settingsRequested);
    m_menu->addSeparator();
    m_menu->addAction(u"Quit"_s, this, &Tray::quitRequested);
    m_icon->setContextMenu(m_menu);

    connect(m_icon, &QSystemTrayIcon::activated, this, [this](QSystemTrayIcon::ActivationReason reason) {
        if (reason == QSystemTrayIcon::Trigger || reason == QSystemTrayIcon::DoubleClick)
            emit toggleRequested();
    });
}

Tray::~Tray()
{
    m_instanceServer.close();
    if (m_icon)
        m_icon->hide();
    delete m_menu;
}

void Tray::startInstanceServer()
{
    const QString path = instanceSocketPath();
    QLocalServer::removeServer(path);
    m_instanceServer.setSocketOptions(QLocalServer::UserAccessOption);
    if (!m_instanceServer.listen(path))
        return;
    connect(&m_instanceServer, &QLocalServer::newConnection, this, [this] {
        while (QLocalSocket *client = m_instanceServer.nextPendingConnection()) {
            connect(client, &QLocalSocket::readyRead, this, [this, client] {
                if (client->readAll().contains("show"))
                    emit showRequested();
                client->disconnectFromServer();
            });
            connect(client, &QLocalSocket::disconnected, client, &QObject::deleteLater);
        }
    });
}

void Tray::setVisible(bool visible)
{
    if (visible == m_visible)
        return;
    m_visible = visible;
    if (m_icon)
        m_icon->setVisible(visible);
    emit visibleChanged();
}

void Tray::setWindowVisible(bool visible)
{
    if (visible == m_windowVisible)
        return;
    m_windowVisible = visible;
    updateToggleAction();
    emit windowVisibleChanged();
}

void Tray::setStatusText(const QString &text)
{
    if (text == m_statusText)
        return;
    m_statusText = text;
    if (m_icon)
        m_icon->setToolTip(text.isEmpty() ? u"Stewart"_s : u"Stewart — "_s + text);
    emit statusTextChanged();
}

void Tray::updateToggleAction()
{
    if (m_toggleAction)
        m_toggleAction->setText(m_windowVisible ? u"Hide Stewart"_s : u"Show Stewart"_s);
}

void Tray::quit()
{
    if (m_icon)
        m_icon->hide();
    QCoreApplication::quit();
}
