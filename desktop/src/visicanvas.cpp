#include "visicanvas.h"

#include <QQuickWindow>
#include <QSGGeometryNode>
#include <QSGMaterial>
#include <QSGTexture>

#include <cstring>
#include <memory>

using namespace Qt::StringLiterals;

namespace {

constexpr int UniformsAt = 80; // in the shaders' uniform block, after the matrix and the opacity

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
    , m_driver(this)
{
    setFlag(ItemHasContents);
    m_clock.start();
}

VisiCanvas::~VisiCanvas()
{
    m_driver.stop();
}

void VisiCanvas::setRate(int rate)
{
    if (rate == m_rate)
        return;
    m_rate = rate;
    emit rateChanged();
}

void VisiCanvas::setActive(bool active)
{
    if (active == m_active)
        return;
    m_active = active;
    emit activeChanged();
    updateRunning();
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

void VisiCanvas::onTick()
{
    if (!m_active || !isVisible() || !window() || !window()->isVisible())
        return;
    const qint64 nowNs = m_clock.nsecsElapsed();
    if (m_rate > 0 && m_lastEmitNs >= 0) {
        // Subtract 2 ms tolerance so vsync intervals (e.g. 16.67 ms / 6.94 ms) stay phase-locked without skipping.
        const qint64 minStepNs = (1'000'000'000LL / m_rate) - 2'000'000LL;
        if (nowNs - m_lastEmitNs < minStepNs)
            return;
    }
    m_lastEmitNs = nowNs;
    emit frame(static_cast<double>(nowNs) * 1e-6);
}

void VisiCanvas::updateRunning()
{
    const bool shouldRun = m_active && isVisible() && window() && window()->isVisible()
                           && window()->visibility() != QWindow::Minimized;
    if (shouldRun) {
        if (m_driver.state() != QAbstractAnimation::Running) {
            m_lastEmitNs = -1;
            m_starting = true;
            m_driver.start();
            m_starting = false;
        }
    } else if (m_driver.state() == QAbstractAnimation::Running) {
        m_driver.stop();
    }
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
