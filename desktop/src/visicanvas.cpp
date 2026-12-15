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
{
    setFlag(ItemHasContents);
    m_timer.setTimerType(Qt::PreciseTimer);
    m_timer.setInterval(1000 / m_rate);
    connect(&m_timer, &QTimer::timeout, this, [this] {
        if (isVisible() && window() && window()->isExposed())
            emit frame(m_clock.elapsed());
    });
    m_clock.start();
    m_timer.start();
}

void VisiCanvas::setRate(int rate)
{
    if (rate == m_rate)
        return;
    m_rate = rate;
    m_timer.setInterval(1000 / rate);
    emit rateChanged();
}

void VisiCanvas::setOutline(int width, int height, const QByteArray &rgba)
{
    m_outline = QImage(reinterpret_cast<const uchar *>(rgba.constData()), width, height, 4 * width,
                       QImage::Format_RGBA8888_Premultiplied).copy();
    m_newOutline = true;
}

void VisiCanvas::draw(const QByteArray &uniforms)
{
    m_uniforms = QByteArray(uniforms.constData(), uniforms.size()); // a copy: the engine goes on writing to its own
    update();
}

QSGNode *VisiCanvas::updatePaintNode(QSGNode *old, UpdatePaintNodeData *)
{
    if (m_uniforms.isEmpty() || m_outline.isNull()) {
        delete old;
        return nullptr;
    }
    auto *node = static_cast<QSGGeometryNode *>(old);
    if (!node) {
        node = new QSGGeometryNode;
        node->setGeometry(new QSGGeometry(QSGGeometry::defaultAttributes_TexturedPoint2D(), 4));
        node->setMaterial(new Material);
        node->setFlags(QSGNode::OwnsGeometry | QSGNode::OwnsMaterial);
    }
    QSGGeometry::updateTexturedRectGeometry(node->geometry(), boundingRect(), QRectF(0, 0, 1, 1));
    auto *material = static_cast<Material *>(node->material());
    material->uniforms = m_uniforms;
    if (!material->outline || m_newOutline) {
        material->outline.reset(window()->createTextureFromImage(m_outline));
        material->outline->setFiltering(QSGTexture::Linear);
        m_newOutline = false;
    }
    node->markDirty(QSGNode::DirtyGeometry | QSGNode::DirtyMaterial);
    return node;
}
