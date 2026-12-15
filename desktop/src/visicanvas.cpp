#include "visicanvas.h"

#include <QEvent>
#include <QHoverEvent>
#include <QMouseEvent>
#include <QQuickWindow>
#include <QSGGeometryNode>
#include <QSGMaterial>
#include <QSGTexture>
#include <QScreen>

#include <algorithm>
#include <cmath>
#include <cstring>
#include <memory>

using namespace Qt::StringLiterals;

namespace {

constexpr int UniformsAt = 80; // in the shaders' uniform block, after the matrix and the opacity
constexpr qint64 PointerLivelyNs = 1'200'000'000LL;

class Material : public QSGMaterial
{
public:
    Material() { setFlag(Blending); }

    QSGMaterialType *type() const override
    {
        static QSGMaterialType type;
        return &type;
    }
    int compare(const QSGMaterial *other) const override { return this == other ? 0 : this < other ? -1 : 1; }
    QSGMaterialShader *createShader(QSGRendererInterface::RenderMode) const override;

    QByteArray uniforms;
    std::unique_ptr<QSGTexture> outline;
};

class Shader : public QSGMaterialShader
{
public:
    Shader()
    {
        setShaderFileName(VertexStage, u":/qt/qml/Stewart/qml/shaders/visi.vert.qsb"_s);
        setShaderFileName(FragmentStage, u":/qt/qml/Stewart/qml/shaders/visi.frag.qsb"_s);
    }

    bool updateUniformData(RenderState &state, QSGMaterial *material, QSGMaterial *) override
    {
        char *block = state.uniformData()->data();
        const QMatrix4x4 matrix = state.combinedMatrix();
        const float opacity = state.opacity();
        std::memcpy(block, matrix.constData(), 64);
        std::memcpy(block + 64, &opacity, 4);
        const QByteArray &uniforms = static_cast<Material *>(material)->uniforms;
        Q_ASSERT(UniformsAt + uniforms.size() <= state.uniformData()->size());
        std::memcpy(block + UniformsAt, uniforms.constData(), uniforms.size());
        return true;
    }

    void updateSampledImage(RenderState &state, int, QSGTexture **texture, QSGMaterial *material, QSGMaterial *) override
    {
        *texture = static_cast<Material *>(material)->outline.get();
        (*texture)->commitTextureOperations(state.rhi(), state.resourceUpdateBatch());
    }
};

QSGMaterialShader *Material::createShader(QSGRendererInterface::RenderMode) const
{
    return new Shader;
}

}

VisiCanvas::VisiCanvas(QQuickItem *parent)
    : QQuickItem(parent)
{
    setFlag(ItemHasContents);
    m_timer.setTimerType(Qt::PreciseTimer);
    m_timer.setSingleShot(true);
    connect(&m_timer, &QTimer::timeout, this, &VisiCanvas::onTick);
    m_clock.start();
}

VisiCanvas::~VisiCanvas()
{
    m_timer.stop();
    if (m_filteredWindow)
        m_filteredWindow->removeEventFilter(this);
}

void VisiCanvas::setRate(int rate)
{
    if (rate == m_rate)
        return;
    m_rate = rate;
    emit rateChanged();
    if (m_timer.isActive()) {
        const qint64 nowNs = m_clock.nsecsElapsed();
        const qint64 targetStep = stepNs(nowNs);
        if (m_nextFrameNs - nowNs > targetStep) {
            m_nextFrameNs = nowNs + targetStep;
            scheduleNext(nowNs);
        }
    }
}

void VisiCanvas::setLivelyRate(int rate)
{
    if (rate == m_livelyRate)
        return;
    m_livelyRate = rate;
    emit livelyRateChanged();
}

void VisiCanvas::setActive(bool active)
{
    if (active == m_active)
        return;
    m_active = active;
    emit activeChanged();
    updateRunning();
    updateEventFilter();
}

void VisiCanvas::setTrackPointer(bool track)
{
    if (track == m_trackPointer)
        return;
    m_trackPointer = track;
    emit trackPointerChanged();
    updateEventFilter();
}

void VisiCanvas::setOutline(int width, int height, const QByteArray &rgba)
{
    // Format_RGBA8888_Premultiplied tells Qt Quick the 4 bytes per pixel are already in final GPU RGBA8 layout
    // so it uploads (R, G, B, A) verbatim without multiplying RGB by A (B and A hold the precomputed 16-bit slope).
    m_outline = QImage(reinterpret_cast<const uchar *>(rgba.constData()), width, height, 4 * width,
                       QImage::Format_RGBA8888_Premultiplied).copy();
    m_newOutline = true;
}

void VisiCanvas::draw(const QByteArray &uniforms)
{
    if (m_uniforms.size() != uniforms.size())
        m_uniforms.resize(uniforms.size());
    std::memcpy(m_uniforms.data(), uniforms.constData(), uniforms.size());
    update();
}

qint64 VisiCanvas::stepNs(qint64 nowNs) const
{
    qreal refreshHz = 60.0;
    if (QQuickWindow *win = window()) {
        if (QScreen *scr = win->screen()) {
            const qreal r = scr->refreshRate();
            if (r >= 24.0 && r <= 360.0)
                refreshHz = r;
        }
    }
    int targetHz = m_rate > 0 ? m_rate : 60;
    if (m_trackPointer && nowNs < m_pointerLivelyUntilNs)
        targetHz = std::max(targetHz, m_livelyRate > 0 ? m_livelyRate : 60);
    // Snap to an exact integer divisor of the monitor refresh rate so frames never beat against vsync.
    const int div = std::max(1, static_cast<int>(std::lround(refreshHz / static_cast<qreal>(targetHz))));
    return static_cast<qint64>(std::llround(1e9 * static_cast<qreal>(div) / refreshHz));
}

void VisiCanvas::scheduleNext(qint64 nowNs)
{
    const qint64 delayNs = m_nextFrameNs - nowNs;
    const int delayMs = delayNs <= 0 ? 1 : std::max(1, static_cast<int>(std::llround(static_cast<double>(delayNs) * 1e-6)));
    m_timer.start(delayMs);
}

void VisiCanvas::onTick()
{
    if (!m_active || !isVisible() || !window() || !window()->isVisible())
        return;

    const qint64 nowNs = m_clock.nsecsElapsed();
    m_lastEmitNs = nowNs;

    if (m_pointerDirty) {
        m_pointerDirty = false;
        if (m_pointerPresent) {
            const QPointF local = mapFromScene(m_pointerPos);
            emit pointerMoved(local.x(), local.y());
        } else {
            emit pointerLeft();
        }
    }

    emit frame(static_cast<double>(nowNs) * 1e-6);

    if (!m_active || !isVisible() || !window() || !window()->isVisible())
        return;

    const qint64 step = stepNs(nowNs);
    if (m_nextFrameNs < 0 || nowNs - m_nextFrameNs > step)
        m_nextFrameNs = nowNs + step;
    else
        m_nextFrameNs += step;
    scheduleNext(nowNs);
}

void VisiCanvas::updateRunning()
{
    const bool shouldRun = m_active && isVisible() && window() && window()->isVisible()
                           && window()->visibility() != QWindow::Minimized;
    if (shouldRun) {
        if (!m_timer.isActive()) {
            const qint64 nowNs = m_clock.nsecsElapsed();
            m_nextFrameNs = nowNs;
            m_timer.start(0);
        }
    } else {
        m_timer.stop();
        m_nextFrameNs = -1;
    }
}

void VisiCanvas::updateEventFilter()
{
    QQuickWindow *want = (m_trackPointer && m_active) ? window() : nullptr;
    if (m_filteredWindow == want)
        return;
    if (m_filteredWindow)
        m_filteredWindow->removeEventFilter(this);
    m_filteredWindow = want;
    if (m_filteredWindow)
        m_filteredWindow->installEventFilter(this);
}

bool VisiCanvas::eventFilter(QObject *watched, QEvent *event)
{
    if (watched != m_filteredWindow)
        return false;

    const QEvent::Type type = event->type();
    if (type == QEvent::MouseMove || type == QEvent::HoverMove) {
        m_pointerPos = type == QEvent::MouseMove
                           ? static_cast<QMouseEvent *>(event)->position()
                           : static_cast<QHoverEvent *>(event)->position();
        m_pointerPresent = true;
        m_pointerDirty = true;
        const qint64 nowNs = m_clock.nsecsElapsed();
        m_pointerLivelyUntilNs = nowNs + PointerLivelyNs;
        // If we were idling at a slow cadence, pull the next frame forward immediately so tracking feels instant.
        if (m_timer.isActive()) {
            const qint64 fastStep = stepNs(nowNs);
            if (m_lastEmitNs >= 0 && nowNs - m_lastEmitNs >= fastStep) {
                m_nextFrameNs = nowNs;
                m_timer.start(0);
            } else if (m_nextFrameNs - nowNs > fastStep) {
                m_nextFrameNs = (m_lastEmitNs >= 0 ? m_lastEmitNs : nowNs) + fastStep;
                scheduleNext(nowNs);
            }
        }
    } else if (type == QEvent::Leave) {
        m_pointerPresent = false;
        m_pointerDirty = true;
    }
    return false;
}

void VisiCanvas::itemChange(ItemChange change, const ItemChangeData &value)
{
    QQuickItem::itemChange(change, value);
    if (change == ItemVisibleHasChanged) {
        updateRunning();
    } else if (change == ItemSceneChange) {
        disconnect(m_windowVisibleConn);
        disconnect(m_windowVisibilityConn);
        if (QQuickWindow *win = value.window) {
            m_windowVisibleConn = connect(win, &QWindow::visibleChanged, this, &VisiCanvas::updateRunning);
            m_windowVisibilityConn = connect(win, &QWindow::visibilityChanged, this, &VisiCanvas::updateRunning);
        }
        updateEventFilter();
        updateRunning();
    }
}

void VisiCanvas::geometryChange(const QRectF &newGeometry, const QRectF &oldGeometry)
{
    QQuickItem::geometryChange(newGeometry, oldGeometry);
    if (newGeometry.size() != oldGeometry.size())
        m_geometryDirty = true;
}

QSGNode *VisiCanvas::updatePaintNode(QSGNode *old, UpdatePaintNodeData *)
{
    if (m_uniforms.isEmpty() || m_outline.isNull()) {
        delete old;
        return nullptr;
    }
    auto *node = static_cast<QSGGeometryNode *>(old);
    QSGNode::DirtyState dirty = QSGNode::DirtyMaterial;
    if (!node) {
        node = new QSGGeometryNode;
        node->setGeometry(new QSGGeometry(QSGGeometry::defaultAttributes_TexturedPoint2D(), 4));
        node->setMaterial(new Material);
        node->setFlags(QSGNode::OwnsGeometry | QSGNode::OwnsMaterial);
        m_geometryDirty = true;
    }
    if (m_geometryDirty) {
        QSGGeometry::updateTexturedRectGeometry(node->geometry(), boundingRect(), QRectF(0, 0, 1, 1));
        dirty |= QSGNode::DirtyGeometry;
        m_geometryDirty = false;
    }
    auto *material = static_cast<Material *>(node->material());
    if (material->uniforms.size() != m_uniforms.size())
        material->uniforms.resize(m_uniforms.size());
    std::memcpy(material->uniforms.data(), m_uniforms.constData(), m_uniforms.size());
    if (!material->outline || m_newOutline) {
        material->outline.reset(window()->createTextureFromImage(m_outline, QQuickWindow::TextureIsOpaque));
        material->outline->setFiltering(QSGTexture::Linear);
        m_newOutline = false;
    }
    node->markDirty(dirty);
    return node;
}
