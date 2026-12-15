#pragma once

#include <QElapsedTimer>
#include <QImage>
#include <QMetaObject>
#include <QPointF>
#include <QPointer>
#include <QQuickItem>
#include <QTimer>
#include <QtQml/qqmlregistration.h>

class QQuickWindow;

// Draws visi, Stewart's face, with shaders/visi.frag. Uses a drift-compensated timer snapped to an exact integer
// divisor of the monitor's refresh rate so Qt's render thread sleeps between frames (low CPU) while staying
// phase-aligned with vsync. Optional C++ pointer tracking coalesces high-polling mouse events without QML overhead.
class VisiCanvas : public QQuickItem
{
    Q_OBJECT
    QML_ELEMENT
    Q_PROPERTY(int rate READ rate WRITE setRate NOTIFY rateChanged)
    Q_PROPERTY(int livelyRate READ livelyRate WRITE setLivelyRate NOTIFY livelyRateChanged)
    Q_PROPERTY(bool active READ active WRITE setActive NOTIFY activeChanged)
    Q_PROPERTY(bool trackPointer READ trackPointer WRITE setTrackPointer NOTIFY trackPointerChanged)

public:
    explicit VisiCanvas(QQuickItem *parent = nullptr);
    ~VisiCanvas() override;

    int rate() const { return m_rate; }
    void setRate(int rate);

    int livelyRate() const { return m_livelyRate; }
    void setLivelyRate(int rate);

    bool active() const { return m_active; }
    void setActive(bool active);

    bool trackPointer() const { return m_trackPointer; }
    void setTrackPointer(bool track);

    Q_INVOKABLE void setOutline(int width, int height, const QByteArray &rgba);
    Q_INVOKABLE void draw(const QByteArray &uniforms);

signals:
    void rateChanged();
    void livelyRateChanged();
    void activeChanged();
    void trackPointerChanged();
    void pointerMoved(double x, double y);
    void pointerLeft();
    void frame(double milliseconds); // since the first one

protected:
    QSGNode *updatePaintNode(QSGNode *old, UpdatePaintNodeData *) override;
    void itemChange(ItemChange change, const ItemChangeData &value) override;
    void geometryChange(const QRectF &newGeometry, const QRectF &oldGeometry) override;
    bool eventFilter(QObject *watched, QEvent *event) override;

private:
    qint64 stepNs(qint64 nowNs) const;
    void onTick();
    void scheduleNext(qint64 nowNs);
    void updateRunning();
    void updateEventFilter();

    int m_rate = 24;
    int m_livelyRate = 60;
    bool m_active = true;
    bool m_trackPointer = false;
    QTimer m_timer;
    QElapsedTimer m_clock;
    qint64 m_lastEmitNs = -1;
    qint64 m_nextFrameNs = -1;
    qint64 m_pointerLivelyUntilNs = -1;
    QPointF m_pointerPos;
    bool m_pointerPresent = false;
    bool m_pointerDirty = false;
    QPointer<QQuickWindow> m_filteredWindow;
    QMetaObject::Connection m_windowVisibleConn;
    QMetaObject::Connection m_windowVisibilityConn;
    QImage m_outline;
    bool m_newOutline = false;
    bool m_geometryDirty = true;
    QByteArray m_uniforms;
};
