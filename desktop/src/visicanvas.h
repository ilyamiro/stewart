#pragma once

#include <QAbstractAnimation>
#include <QElapsedTimer>
#include <QImage>
#include <QMetaObject>
#include <QQuickItem>
#include <QtQml/qqmlregistration.h>

// Draws visi, Stewart's face, with shaders/visi.frag. The engine (qml/visi.mjs) computes the uniforms of each frame, as a
// block of memory that goes to the graphics card as it is. Frames are driven by Qt's vsync-locked animation driver while
// `active`, visible, and exposed; `rate` <= 0 runs at native vsync, positive values throttle to vsync-aligned steps.
class VisiCanvas : public QQuickItem
{
    Q_OBJECT
    QML_ELEMENT
    Q_PROPERTY(int rate READ rate WRITE setRate NOTIFY rateChanged)
    Q_PROPERTY(bool active READ active WRITE setActive NOTIFY activeChanged)

public:
    explicit VisiCanvas(QQuickItem *parent = nullptr);
    ~VisiCanvas() override;

    int rate() const { return m_rate; }
    void setRate(int rate);

    bool active() const { return m_active; }
    void setActive(bool active);

    Q_INVOKABLE void setOutline(int width, int height, const QByteArray &rgba);
    Q_INVOKABLE void draw(const QByteArray &uniforms);

signals:
    void rateChanged();
    void activeChanged();
    void frame(double milliseconds); // since the first one

protected:
    QSGNode *updatePaintNode(QSGNode *old, UpdatePaintNodeData *) override;
    void itemChange(ItemChange change, const ItemChangeData &value) override;
    void geometryChange(const QRectF &newGeometry, const QRectF &oldGeometry) override;

private:
    class Driver : public QAbstractAnimation
    {
    public:
        explicit Driver(VisiCanvas *canvas) : QAbstractAnimation(canvas), m_canvas(canvas) {}
        int duration() const override { return -1; }
    protected:
        void updateCurrentTime(int) override { if (!m_canvas->m_starting) m_canvas->onTick(); }
    private:
        VisiCanvas *m_canvas;
    };

    void onTick();
    void updateRunning();

    int m_rate = 0; // 0 = native monitor vsync
    bool m_active = true;
    bool m_starting = false;
    Driver m_driver;
    QElapsedTimer m_clock;
    qint64 m_lastEmitNs = -1;
    QMetaObject::Connection m_windowVisibleConn;
    QMetaObject::Connection m_windowVisibilityConn;
    QImage m_outline;
    bool m_newOutline = false;
    bool m_geometryDirty = true;
    QByteArray m_uniforms;
};
