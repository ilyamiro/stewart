#include "tray.h"

#include <QApplication>
#include <QDir>
#include <QFont>
#include <QFontDatabase>
#include <QIcon>
#include <QQmlApplicationEngine>
#include <QQuickImageProvider>
#include <QQuickStyle>

// image://icon/NAME is an icon of the desktop's icon theme: a name from a program's desktop entry, or a path.
class IconProvider : public QQuickImageProvider
{
public:
    IconProvider() : QQuickImageProvider(QQuickImageProvider::Pixmap) {}

    QPixmap requestPixmap(const QString &id, QSize *size, const QSize &requestedSize) override
    {
        const QPixmap icon = QIcon::fromTheme(QUrl::fromPercentEncoding(id.toUtf8())).pixmap(requestedSize, 1.0);
        *size = icon.size();
        return icon;
    }
};

int main(int argc, char *argv[])
{
    // A platform theme such as qt6ct would replace the app's font while it runs. The variable is put back for the
    // programs started from here: Stewart, and what Stewart opens.
    const QByteArray theme = qgetenv("QT_QPA_PLATFORMTHEME");
    qputenv("QT_QPA_PLATFORMTHEME", "generic");
    QApplication app(argc, argv);
    if (theme.isEmpty())
        qunsetenv("QT_QPA_PLATFORMTHEME");
    else
        qputenv("QT_QPA_PLATFORMTHEME", theme);

    QApplication::setApplicationName("stewart-desktop");
    QApplication::setApplicationDisplayName("Stewart");
    QApplication::setDesktopFileName("stewart-desktop");
    QApplication::setWindowIcon(QIcon(":/qt/qml/Stewart/stewart.png"));
    app.setQuitOnLastWindowClosed(false);

    if (Tray::activateExisting())
        return 0;

    for (const QFileInfo &font : QDir(FONT_DIR).entryInfoList(QDir::Files))
        QFontDatabase::addApplicationFont(font.filePath());
    QFont font("Inter");
    font.setPixelSize(14);
    QApplication::setFont(font);

    QQuickStyle::setStyle("Basic");
    QQmlApplicationEngine engine;
    engine.addImageProvider("icon", new IconProvider);
    QObject::connect(&engine, &QQmlApplicationEngine::objectCreationFailed, &app,
                     [] { QCoreApplication::exit(1); }, Qt::QueuedConnection);
    engine.loadFromModule("Stewart", "Main");
    return app.exec();
}
