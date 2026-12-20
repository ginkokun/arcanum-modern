#include "src/art_editor.hpp"
#include <QtTest>
#include <iostream>
#include <random>

using namespace worlded;
void require(bool value,const char* message) {if(!value)throw std::runtime_error(message);}
template<class F> void rejects(F fn) {bool caught=false;try{fn();}catch(const std::exception&){caught=true;}require(caught,"Malformed ART accepted");}
void put(Bytes& b,std::size_t at,std::uint32_t n) {for(unsigned i=0;i<4;++i)b.at(at+i)=std::uint8_t(n>>(8*i));}
std::uint32_t get(const Bytes& b,std::size_t at) {return b.at(at)|(b.at(at+1)<<8)|(b.at(at+2)<<16)|(std::uint32_t(b.at(at+3))<<24);}

void formats() {
    // Independent fixture, literal + repeat packets, signed metadata, nonzero
    // pointer stubs and trailing data: the editor must retain all of them.
    Bytes bytes(132+1024+28,0);put(bytes,0,0x41);put(bytes,4,12);put(bytes,8,8);
    put(bytes,12,0x12345678);put(bytes,28,0xffffffff);put(bytes,32,1);put(bytes,36,0xabcdef);
    put(bytes,68,8);put(bytes,100,0xfedcba);put(bytes,132+4,0x123456);put(bytes,132+8,0xabcdef);
    const std::size_t header=132+1024;
    put(bytes,header,4);put(bytes,header+4,2);put(bytes,header+8,6);put(bytes,header+12,0xfffffffd);
    put(bytes,header+16,2);put(bytes,header+20,0xfffffffb);put(bytes,header+24,6);
    bytes.insert(bytes.end(),{3,1,0x82,0,2,3,2,0xee}); // Seven encoded bytes, one unused trailing byte.
    put(bytes,header+8,7);
    Art art(bytes);art.validate();require(art.encode()==bytes,"Read/write changed bytes");
    require(art.indexed(0,0)==Bytes({1,1,1,0,2,2,2,2}),"RLE decoding");
    require(art.flags()==0x41 && art.action_frame()==-1,"Header metadata");
    auto rgba=art.rgba(0,0);require(rgba[0]==0x12 && rgba[1]==0x34 && rgba[2]==0x56 && rgba[15]==0,"Palette and transparency");
    art.set_anchor(0,0,-7,15);art.set_offset(0,0,-11,21);art.set_fps(17);art.set_action_frame(0);
    auto expected=bytes;put(expected,header+12,std::uint32_t(-7));put(expected,header+16,15);
    put(expected,header+20,std::uint32_t(-11));put(expected,header+24,21);put(expected,4,17);put(expected,28,0);
    require(art.encode()==expected,"Metadata edits changed unrelated bytes");
    auto p=art.palette(0);p[1]=0xdeadbeef;art.set_palette(3,p);art.set_palette(1,p);art.set_palette(2,p);
    Art reread(art.encode());reread.validate();require(reread.palette(3)[1]==0xdeadbeef,"Extra palettes lost");
    require(reread.indexed(0,0)==art.indexed(0,0) && reread.frame(0,0).hot_x==-7,"Adding palettes shifted frame data incorrectly");
    auto bad=bytes;put(bad,header+8,2);bad[header+28]=0;rejects([&]{Art(bad).validate();});
    bad=bytes;bad.resize(header+28+6);rejects([&]{Art(bad).validate();});
    bad=bytes;put(bad,header,0xffffffff);rejects([&]{(void)Art(bad);});
    bad=bytes;put(bad,32,0);rejects([&]{(void)Art(bad);});
    bad=bytes;bad[header+28]=127;rejects([&]{Art(bad).validate();});
    bad=bytes;put(bad,header+8,2);bad[header+28]=1;rejects([&]{Art(bad).validate();});
    bad=bytes;put(bad,header+8,0);require(Art(bad).indexed(0,0)==Bytes(8,0),"Empty legacy frame");
    rejects([&]{art.set_action_frame(1);});rejects([&]{art.set_fps(0);});rejects([&]{art.set_palette(4,p);});
    rejects([&]{art.indexed(8,0);});
    std::vector<ArtFrame> frames;std::vector<Bytes> pixels;std::mt19937 rng(117);
    for(unsigned i=0;i<16;++i) {
        frames.push_back({300,2,0,int(i)-8,16,-2,3});Bytes indices(600,1);
        if(i%2)for(auto& value:indices)value=std::uint8_t(rng());
        pixels.push_back(indices);
    }
    auto generated=Art::create(8,24,p,frames,pixels);auto roundtrip=Art(generated.encode());roundtrip.validate();
    require(roundtrip.rotations()==8 && roundtrip.frames()==2,"Direction/frame count");
    require(roundtrip.frame(0,0).encoded_size<600 && roundtrip.frame(0,1).encoded_size==600,"RLE/raw selection");
    for(unsigned r=0;r<8;++r)for(unsigned f=0;f<2;++f)require(roundtrip.indexed(r,f)==pixels[r*2+f],"Encoded pixels differ");
    require(get(generated.encode(),68)>0 && get(generated.encode(),96)>0,"Rotation size table missing");
    rejects([&]{Art::create(3,10,p,frames,pixels);});
    std::cout<<"ART: lossless edits, four palettes, RLE/raw, eight directions, malformed input passed\n";
}
void pngs() {
    QImage image(256,1,QImage::Format_ARGB32);
    image.setPixel(0,0,qRgba(255,123,45,0));
    for(int x=1;x<256;++x)image.setPixel(x,0,qRgb(x,255-x,42));
    auto art=art_from_pngs({image,image},1,10);auto out=art_image(art,0,0);
    require(out.pixelColor(0,0).alpha()==0,"PNG transparency");
    for(int x=1;x<256;++x)require(out.pixelColor(x,0)==image.pixelColor(x,0),"255-color PNG must be lossless");
    require(art.indexed(0,0)==art.indexed(0,1),"Animation palette differs between frames");
    QTemporaryDir temp;auto path=temp.filePath("roundtrip.png");require(out.save(path),"PNG export");
    auto imported=art_from_pngs({QImage(path)},1,10);require(art_image(imported,0,0)==out,"PNG export/import");
    QImage many(64,64,QImage::Format_ARGB32);for(int y=0;y<64;++y)for(int x=0;x<64;++x)many.setPixel(x,y,qRgb(x*4,y*4,(x+y)*2));
    auto quantized=art_from_pngs({many,many},1,10);require(quantized.indexed(0,0)==quantized.indexed(0,1),"Quantization must be deterministic");
    for(auto index:quantized.indexed(0,0))require(index!=0,"Opaque color became transparent");
    rejects([&]{art_from_pngs({image},8,10);});
    QImage empty(1,1,QImage::Format_ARGB32);empty.fill(Qt::transparent);require(art_from_pngs({empty},1,10).indexed(0,0)==Bytes{0},"All transparent image");
    std::cout<<"PNG: exact colors, alpha, shared quantization and export/import passed\n";
}
void gui() {
    QTemporaryDir temp;QImage image(32,32,QImage::Format_ARGB32);image.fill(QColor("#cda561"));
    std::vector<QImage> images(8,image);auto art=art_from_pngs(images,8,12);auto input=temp.filePath("test.art");
    QFile file(input);require(file.open(QIODevice::WriteOnly),"Fixture write");file.write(reinterpret_cast<const char*>(art.encode().data()),qint64(art.encode().size()));file.close();
    ArtWindow window;window.openFile(input);window.show();QApplication::processEvents();
    auto direction=window.findChild<QComboBox*>("direction");auto hot=window.findChild<QSpinBox*>("hotX");
    require(direction && hot && window.findChild<QTableWidget*>("paletteGrid")->rowCount()==16,"Editor controls missing");
    direction->setCurrentIndex(7);hot->setValue(-12);window.save(false);
    file.open(QIODevice::ReadOnly);auto bytes=file.readAll();file.close();Art edited(Bytes(bytes.begin(),bytes.end()));
    require(edited.frame(7,0).hot_x==-12 && edited.frame(0,0).hot_x==16,"UI edited wrong direction");
    auto mirror=window.findChildren<QCheckBox*>().front();mirror->setChecked(true);direction->setCurrentIndex(1);
    require(hot->value()==-12,"Critter mirror selects direction 7");hot->setValue(10);window.save(false);
    auto view=window.findChild<QGraphicsView*>();auto start=view->mapFromScene(QPointF(21.5,31.5));
    auto end=view->mapFromScene(QPointF(17.5,27.5));
    QTest::mousePress(view->viewport(),Qt::LeftButton,Qt::NoModifier,start);
    QTest::mouseMove(view->viewport(),end);QTest::mouseRelease(view->viewport(),Qt::LeftButton,Qt::NoModifier,end);
    require(hot->value()==14,"Drag anchor in mirrored preview");window.save(false);
    window.findChild<QSpinBox*>("zoom")->setValue(16);QApplication::processEvents();
    require(view->transform().m11()==16,"Pixel zoom");
    require(QDir(temp.path()).mkpath("data/art"),"Resource directory");
    require(QFile::copy(input,temp.filePath("data/art/épreuve.art")),"Accented resource fixture");
#ifdef __APPLE__
    auto decomposed=QStringLiteral("data/art/étude.art").normalized(QString::NormalizationForm_D);
    require(QFile::copy(input,temp.filePath(decomposed)),"Decomposed resource fixture");
#endif
    window.setInstallation(temp.path());window.openResource("art/épreuve.art");
    require(window.windowTitle().startsWith("épreuve.art"),"Accented game resource path");
#ifdef __APPLE__
    window.openResource("art/étude.art");
    require(window.windowTitle().startsWith("étude.art"), "Decomposed game resource path");
    // Match the existing generated-prototype parser: a decimal prefix
    // provides the ID, and the composed suffix remains in the resource key.
    QTemporaryDir generated;
    require(generated.isValid(), "Generated prototype directory");
    const auto stem = QStringLiteral("000123é.pro").normalized(QString::NormalizationForm_D);
    QFile proto(generated.filePath(stem));
    Bytes payload(68, 0);
    put(payload, 0, 119); // v119, prototype type 0, self ID 123.
    payload[4] = payload[5] = 255;
    payload[28] = 1;
    put(payload, 36, 123);
    for (unsigned field = 0; field < 36; ++field) {
        switch (field) {
        case 1:
        case 5:
        case 6:
        case 7:
        case 15:
        case 16:
        case 17:
        case 30:
        case 31:
        case 34:
        case 35:
            payload.push_back(0);
            break;
        default: {
            auto pos = payload.size();
            payload.resize(pos + 4, 0);
            if (field == 18)
                put(payload, pos, 0x4000);
            break;
        }
        }
    }
    payload.resize(payload.size() + 14, 0);
    require(proto.open(QIODevice::WriteOnly)
            && proto.write(reinterpret_cast<const char*>(payload.data()), qint64(payload.size())) == qint64(payload.size()),
        "Decomposed generated prototype fixture");
    proto.close();
    Installation installation(std::filesystem::u8path(temp.path().toStdString()));
    require(installation.add_default_prototypes(std::filesystem::u8path(generated.path().toStdString())) == 1,
        "Generated prototype was not indexed");
    require(installation.read(utf8_cp1252(u8"proto/000123é.pro")) == payload,
        "Generated prototype lookup did not normalize the key and preserve the source bytes");
#endif
    window.close();
    std::cout<<"GUI: direction edits, mirroring, crosshair drag, zoom and atomic save passed\n";
}
void hdItem(const QString& python,const QString& builder) {
    QTemporaryDir tmp;
    const auto root=tmp.filePath("fixture"), store=tmp.filePath("store");
    require(tmp.isValid() && QDir(root).mkpath("data/art"),"HD fixture");
    const auto source=Art::create(1,13,{},{{10,8,0,-2,7,-4,5}},{Bytes(80,2)});
    const auto& original=source.encode();
    QByteArray bytes(reinterpret_cast<const char*>(original.data()),qsizetype(original.size()));
    QFile file(root+"/data/art/item.art");
    require(file.open(QIODevice::WriteOnly) && file.write(bytes)==bytes.size(),"HD source");
    file.close();
    const auto sha=QString::fromLatin1(QCryptographicHash::hash(bytes,QCryptographicHash::Sha256).toHex());
    const auto witness=sha+"@data/art/item.art";
    ArtWindow editor;
    editor.setInstallation(root);
    editor.openResource("art/item.art");
    QImage rgba(20,16,QImage::Format_RGBA8888);
    for(int y=0;y<16;++y) for(int x=0;x<20;++x)
        rgba.setPixel(x,y,qRgba(x+1,y+2,71,(20*y+x)%256));
    auto encode=[](const QImage& image) {
        QBuffer b;
        require(b.open(QIODevice::WriteOnly) && image.save(&b,"PNG"),"HD fixture PNG");
        return b.data();
    };
    auto build=[&](const QByteArray& png) {
        return store+"/"+editor.exportHdItem(png,witness,store,python,builder);
    };
    const auto input=encode(rgba);
    rejects([&]{ build(encode(rgba.copy(0,0,19,16))); });
    rejects([&]{ build(encode(rgba.convertToFormat(QImage::Format_RGB32))); });
    rejects([&]{ editor.exportHdItem(input,"wrong",store,python,builder); });
    rejects([&]{ editor.exportHdItem(input,sha+"@wrong.art",store,python,builder); });
    require(!QFile::exists(store),"Invalid HD input staged a pack");
    const auto pack=build(input);
    require(pack==build(input),"Identical input did not reproduce a version");
    QFile manifest(pack+"/manifest.json");
    require(manifest.open(QIODevice::ReadOnly),"HD manifest missing");
    const auto doc=QJsonDocument::fromJson(manifest.readAll()).object();
    const auto resources=doc["resources"].toArray();
    const auto r=resources.at(0).toObject();
    const auto frames=r["frames"].toArray();
    const auto f=frames.at(0).toObject();
    require(doc["schema_version"]==1 && resources.size()==1 && r["art_path"]=="art/item.art"
        && r["source_sha256"]==sha && r["scale"]==2 && r["fps"]==13 && r["action_frame"]==0
        && frames.size()==1 && f["rotation"]==0 && f["frame"]==0 && f["palette"]==0
        && f["logical_size"].toArray()==QJsonArray{10,8} && f["anchor"].toArray()==QJsonArray{-2,7}
        && f["offset"].toArray()==QJsonArray{-4,5},"Changed HD metadata");
    QImage result(pack+"/"+f["image"].toString());
    result=result.convertToFormat(QImage::Format_RGBA8888);
    require(result.size()==rgba.size(),"Wrong exported image size");
    for(int y=0;y<16;++y) for(int x=0;x<20;++x)
        require(result.pixel(x,y)==rgba.pixel(x,y),"Lost straight RGBA pixels");
    auto checkManifest=[](const QString& path) {
        if (!qEnvironmentVariableIsSet("ARC_HD_MANIFEST_PROBE")) return;
        QProcess probe;
        probe.start(qEnvironmentVariable("ARC_HD_MANIFEST_PROBE"),{path});
        require(probe.waitForStarted(),"Cannot start runtime reader");
        probe.closeWriteChannel();
        require(probe.waitForFinished() && probe.exitCode()==0 &&
            probe.readAllStandardOutput().startsWith("arc-pilot\nready\n"),"v1 runtime reader rejected editor pack");
        std::cout<<"Runtime v1 reader accepted the editor pack\n";
    };
    checkManifest(pack);
    rgba.setPixel(0,0,qRgba(9,8,7,127));
    require(pack!=build(encode(rgba)),"Edited pixels reused the old pack");
    require(file.open(QIODevice::ReadOnly) && file.readAll()==bytes && !QFile::exists(store+"/active"),
        "Export changed source or activated a pack");

    // Exercise the noninteractive entry point with unequal sizes and signed geometry.
    const std::vector<ArtFrame> geometry={{10,8,0,-2,7,-4,5},{4,7,0,1,-1,3,-2},{10,8,0,0,6,-3,-5}};
    auto animation=Art::create(1,17,{},geometry,{Bytes(80,2),Bytes(28,3),Bytes(80,4)});
    animation.set_action_frame(1);
    const auto& encoded=animation.encode();
    QByteArray originalArt(reinterpret_cast<const char*>(encoded.data()),qsizetype(encoded.size()));
    QFile artFile(root+"/data/art/loop.art");
    require(artFile.open(QIODevice::WriteOnly) && artFile.write(originalArt)==originalArt.size(),"Animation fixture");
    artFile.close();
    const auto digest=QCryptographicHash::hash(originalArt,QCryptographicHash::Sha256).toHex();
    const auto seqStore=tmp.filePath("sequence");
    auto run=[&](bool success=true) {
        QProcess cli;
        cli.start(QCoreApplication::applicationDirPath()+"/art-editor",{"--hd-sequence",seqStore,root,
            "art/loop.art",QString::fromLatin1(digest)+"@data/art/loop.art",tmp.path(),"--owned-local"});
        require(cli.waitForFinished() && cli.exitStatus()==QProcess::NormalExit,"Sequence CLI did not finish");
        const auto output=cli.readAllStandardOutput().trimmed();
        if (!success) {
            require(cli.exitCode()!=0 && output.isEmpty() && cli.readAllStandardError().contains("HD frame 1:")
                && !QFile::exists(seqStore),"Bad middle frame was not rejected before staging");
        } else {
            if (cli.exitCode()) throw std::runtime_error(cli.readAllStandardError().toStdString());
            require(output.size()==64,"Missing sequence version");
        }
        return seqStore+"/"+QString::fromLatin1(output);
    };
    const QImage images[]={rgba,rgba.copy(0,0,8,14),rgba.mirrored(true,false)};
    require(images[2].save(tmp.filePath("2.png")) && images[0].save(tmp.filePath("0.png")),"Sequence PNGs");
    run(false); // Missing frame 1 must not shift frame 2 into its place.
    require(images[0].save(tmp.filePath("1.png")),"Wrong size fixture");
    run(false);
    require(images[1].save(tmp.filePath("1.png")),"Middle frame");
    const auto sequence=run();
    require(sequence==run(),"Sequence version changed on repeat");
    QFile output(sequence+"/manifest.json");
    require(output.open(QIODevice::ReadOnly),"Missing sequence manifest");
    const auto resource=QJsonDocument::fromJson(output.readAll()).object()["resources"].toArray().at(0).toObject();
    const auto entries=resource["frames"].toArray();
    require(resource["fps"]==17 && resource["action_frame"]==1 && resource["frames_per_rotation"]==3
        && entries.size()==3,"Lost animation timing");
    for (int i=0;i<3;++i) {
        const auto entry=entries.at(i).toObject();
        const auto& g=geometry[i];
        require(entry["frame"]==i && entry["rotation"]==0 && entry["palette"]==0
            && entry["logical_size"].toArray()==QJsonArray{int(g.width),int(g.height)}
            && entry["anchor"].toArray()==QJsonArray{g.hot_x,g.hot_y}
            && entry["offset"].toArray()==QJsonArray{g.offset_x,g.offset_y},"Wrong sequence geometry or order");
        auto decoded=QImage(sequence+"/"+entry["image"].toString()).convertToFormat(QImage::Format_RGBA8888);
        require(decoded.size()==images[i].size(),"Wrong sequence size");
        for (int y=0;y<decoded.height();++y) for (int x=0;x<decoded.width();++x)
            require(decoded.pixel(x,y)==images[i].pixel(x,y),"Sequence lost straight RGBA pixels");
    }
    checkManifest(sequence);
    require(artFile.open(QIODevice::ReadOnly) && artFile.readAll()==originalArt && !QFile::exists(seqStore+"/active"),
        "Sequence export changed source or activated pack");
}

int main(int argc,char** argv) {
    QApplication app(argc,argv);
    try {
        require(hd_item_spec("art/item.art","sha@data/art/item.art") ==
            R"([["item",[["art/item.art","sha@data/art/item.art"]]]])",
            "Editor planner spec must contain one group with one nested member");
        if (argc==4 && QString::fromLocal8Bit(argv[1])=="--hd-item") {
            hdItem(QString::fromLocal8Bit(argv[2]),QString::fromLocal8Bit(argv[3]));
            return 0;
        }
        formats();pngs();gui();
        auto args=app.arguments();auto game=args.indexOf("--game");
        if(game>=0 && game+1<args.size()) {
            Installation installation(std::filesystem::u8path(args[game+1].toUtf8().constData()));unsigned count=0;
            for(const auto& [name,sources]:installation.resources())if(std::filesystem::path(name).extension()==".art") {
                auto bytes=installation.read(name);Art art(bytes);art.validate();require(art.encode()==bytes,"Installed ART roundtrip differs");
                if(++count==1000)break;
            }
            require(count>0,"No installed ART found");std::cout<<count<<" installed ART files validated without modification\n";
        }
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
