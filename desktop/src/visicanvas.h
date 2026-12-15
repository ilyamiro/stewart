#pragma once

#include <QElapsedTimer>
#include <QImage>
#include <QQuickItem>
#include <QTimer>
#include <QtQml/qqmlregistration.h>

// Draws visi, Stewart's face, with shaders/visi.frag. The engine (qml/visi.mjs) computes the uniforms of each frame, as a
// block of memory that goes to the graphics card as it is. frame() asks for one `rate` times a second, and only while
// the window can be seen.
class VisiCanvas : public QQuickItem
{
    Q_OBJECT
    QML_ELEMENT
    Q_PROPERTY(int rate MEMBER m_rate WRITE setRate NOTIFY rateChanged)

public:
    explicit VisiCanvas(QQuickItem *parent = nullptr);

    void setRate(int rate);

    Q_INVOKABLE void setOutline(int width, int height, const QByteArray &rgba);
    Q_INVOKABLE void draw(const QByteArray &uniforms);

signals:
    void rateChanged();
    void frame(double milliseconds); // since the first one

protected:
    QSGNode *updatePaintNode(QSGNode *old, UpdatePaintNodeData *) override;

private:
    int m_rate = 30;
    QTimer m_timer;
    QElapsedTimer m_clock;
    QImage m_outline;
    bool m_newOutline = false;
    QByteArray m_uniforms;
};
