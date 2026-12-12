#pragma once
#include "worlded/assets.hpp"
#include <QBuffer>
#include <QColorSpace>
#include <QCryptographicHash>
#include <QImage>
#include <QImageReader>
#include <QJsonArray>
#include <QJsonDocument>
#include <QProcess>
#include <QRegularExpression>
#include <QTemporaryFile>
#include <stdexcept>

namespace worlded {
// An HD replacement is a separate image, never a new indexed Art document.
inline QImage hd_item_image(const Art& art, const QByteArray& png) {
    if (art.rotations()!=1 || art.frames()!=1 || art.palette_available(1)
        || art.palette_available(2) || art.palette_available(3))
        throw std::runtime_error("Expected one static frame and palette zero only");
    const auto& frame = art.frame(0,0);
    // PNG IHDR bit depth / colour type: accepting Qt's automatic 16-to-8
    // conversion or an indexed source here would not be a lossless import.
    if (frame.width>8192 || frame.height>8192 || frame.width*frame.height>(1u<<20)
        || png.size()>(17<<20) || png.size()<33 || png[24]!=8 || png[25]!=6)
        throw std::runtime_error("Expected a bounded RGBA8 PNG");
    QBuffer input;
    input.setData(png);
    input.open(QIODevice::ReadOnly);
    QImageReader reader(&input,"PNG");
    reader.setAutoDetectImageFormat(false);
    const QSize expected(int(frame.width*2),int(frame.height*2));
    if (reader.size()!=expected) throw std::runtime_error("Expected exactly 2x logical size");
    const auto image = reader.read();
    if (image.size()!=expected || (image.colorSpace().isValid() && image.colorSpace()!=QColorSpace(QColorSpace::SRgb)))
        throw std::runtime_error("Invalid PNG or non-sRGB colour space");
    auto rgba = image.convertToFormat(QImage::Format_RGBA8888);
    if (rgba.isNull()) throw std::runtime_error("Cannot decode RGBA");
    return rgba;
}

// QJsonArray{array} can select the copy constructor instead of nesting a
// singleton. Keep the planner's group and member lists explicit on every compiler.
inline QByteArray hd_item_spec(const QString& resource, const QString& witness) {
    QJsonArray members, groups;
    members.append(QJsonArray{resource,witness});
    groups.append(QJsonArray{"item",members});
    return QJsonDocument(groups).toJson(QJsonDocument::Compact);
}

// Build-tree pilot: only for owned local inputs, with an independent SHA256@ORIGIN.
// The existing builder owns the metadata, PNG encoding, hashes and private store.
inline QString export_hd_item(const Art& art, const QString& root, const QString& resource,
                              const QString& witness, const QByteArray& png, const QString& store,
                              const QString& python, const QString& builder) {
    const auto& bytes = art.encode();
    const auto sha = QCryptographicHash::hash(
        QByteArrayView(reinterpret_cast<const char*>(bytes.data()),qsizetype(bytes.size())),
        QCryptographicHash::Sha256).toHex();
    if (!witness.startsWith(QString::fromLatin1(sha)+"@"))
        throw std::runtime_error("ART document does not match the witness");
    const auto image = hd_item_image(art,png);
    const auto spec = hd_item_spec(resource,witness);
    QTemporaryFile file;
    if (!file.open() || file.write(spec)!=spec.size() || !file.flush())
        throw std::runtime_error("Cannot stage the source witness");
    QProcess process;
    process.start(python,{builder,"build",store,root,"Arcanum","editor",file.fileName(),"--owned-local"});
    if (!process.waitForStarted() ||
        process.write(reinterpret_cast<const char*>(image.constBits()),image.sizeInBytes())!=image.sizeInBytes())
        throw std::runtime_error("Cannot send the HD item to arc-hd");
    process.closeWriteChannel();
    if (!process.waitForFinished(60000) || process.exitStatus()!=QProcess::NormalExit || process.exitCode())
        throw std::runtime_error("arc-hd export failed: "+process.readAllStandardError().toStdString());
    const QString version = QString::fromLatin1(process.readAllStandardOutput().trimmed());
    if (!QRegularExpression("^[0-9a-f]{64}$").match(version).hasMatch())
        throw std::runtime_error("Missing arc-hd version");
    return version;
}
}
