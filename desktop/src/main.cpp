#include <QDir>
#include <QFont>
#include <QFontDatabase>
#include <QGuiApplication>
#include <QIcon>
#include <QQmlApplicationEngine>
#include <QQuickStyle>

int main(int argc, char *argv[])
{
    // A platform theme such as qt6ct would replace the app's font while it runs. The variable is put back for the
    // programs started from here: Stewart, and what Stewart opens.
    const QByteArray theme = qgetenv("QT_QPA_PLATFORMTHEME");
    qputenv("QT_QPA_PLATFORMTHEME", "generic");
    QGuiApplication app(argc, argv);
    if (theme.isEmpty())
        qunsetenv("QT_QPA_PLATFORMTHEME");
    else
        qputenv("QT_QPA_PLATFORMTHEME", theme);

    QGuiApplication::setApplicationName("stewart-desktop");
    QGuiApplication::setApplicationDisplayName("Stewart");
    QGuiApplication::setDesktopFileName("stewart-desktop");
    QGuiApplication::setWindowIcon(QIcon(":/qt/qml/Stewart/stewart.png"));

    for (const QFileInfo &font : QDir(FONT_DIR).entryInfoList(QDir::Files))
        QFontDatabase::addApplicationFont(font.filePath());
    QFont font("Inter");
    font.setPixelSize(14);
    QGuiApplication::setFont(font);

    QQuickStyle::setStyle("Basic");
    QQmlApplicationEngine engine;
    QObject::connect(&engine, &QQmlApplicationEngine::objectCreationFailed, &app,
                     [] { QCoreApplication::exit(1); }, Qt::QueuedConnection);
    engine.loadFromModule("Stewart", "Main");
    return app.exec();
}
