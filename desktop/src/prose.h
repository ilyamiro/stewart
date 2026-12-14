#pragma once

#include <QColor>
#include <QObject>
#include <QQuickTextDocument>
#include <QtQml/qqmlregistration.h>

// Gives the markdown a TextEdit shows the spacing, the tables, the link colour and the inline code style Qt's renderer has no options for.
class ProseStyle : public QObject
{
    Q_OBJECT
    QML_ELEMENT
    Q_PROPERTY(QQuickTextDocument *document MEMBER m_document REQUIRED)
    Q_PROPERTY(QString codeFont MEMBER m_codeFont REQUIRED)
    Q_PROPERTY(QColor linkColor MEMBER m_linkColor REQUIRED)
    Q_PROPERTY(QColor borderColor MEMBER m_borderColor REQUIRED)
    Q_PROPERTY(QColor codeBackground MEMBER m_codeBackground REQUIRED)

public:
    using QObject::QObject;

    // To be called whenever the text has changed.
    Q_INVOKABLE void apply();

private:
    QQuickTextDocument *m_document = nullptr;
    QString m_codeFont;
    QColor m_linkColor;
    QColor m_borderColor;
    QColor m_codeBackground;
    bool m_applying = false; // changing the format counts as a change of the text
};
