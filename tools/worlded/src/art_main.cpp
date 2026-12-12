#include "art_editor.hpp"
#include <iostream>

#ifdef Q_OS_UNIX
static constexpr auto sequenceUsage =
    "art-editor --hd-sequence STORE ROOT ART SHA256@ORIGIN FRAMES --owned-local";

static int hdSequence(int argc,char** argv) try {
    QCoreApplication app(argc,argv); // no display or event loop
    const auto args=app.arguments();
    if (args.size()!=8 || args.last()!="--owned-local") throw std::runtime_error(sequenceUsage);
    const auto builder=app.applicationDirPath()+"/arc-hd.py";
    if (!QFileInfo(builder).isFile()) throw std::runtime_error("Run the build-tree art-editor beside arc-hd.py");
    worlded::Installation install(std::filesystem::u8path(args[3].toStdString()));
    worlded::Art art(install.read(args[4].toStdString()));
    if (art.frames()<2) throw std::runtime_error("Expected an animated ART with at least two frames");
    const QDir frames(args[6]);
    auto readPng=[&](unsigned i) {
        QFile file(frames.filePath(QString::number(i)+".png"));
        const QFileInfo info(file);
        if (!info.isFile() || info.isSymLink() || !file.open(QIODevice::ReadOnly))
            throw std::runtime_error("Provide a regular, readable "+info.fileName().toStdString());
        return file.read((17<<20)+1);
    };
    const auto version=worlded::export_hd_frames(art,args[3],args[4],args[5],readPng,args[2],"python3",builder);
    std::cout<<version.toStdString()<<'\n';
    return 0;
} catch (const std::exception& e) {std::cerr<<"art-editor: "<<e.what()<<'\n';return 1;}
#endif

int main(int argc,char** argv) {
#ifdef Q_OS_UNIX
    if (argc>1 && std::string(argv[1])=="--hd-sequence") return hdSequence(argc,argv);
#endif
    for(int i=1;i<argc;++i) if(std::string(argv[i])=="--help") {
        std::cout<<"ART Editor Renaissance\n  art-editor [FILE.art] [--game DIR] [--resource art/PATH.art]\n  art-editor --smoke-test\n";
#ifdef Q_OS_UNIX
        std::cout<<"  "<<sequenceUsage<<'\n';
#endif
        return 0;
    }
    QApplication app(argc,argv);QApplication::setApplicationName("ART Editor Renaissance");
    worlded::ArtWindow window;auto args=app.arguments();
    try {
        QString game,resource,file,snapshot;bool smoke=false;
        for(int i=1;i<args.size();++i) {
            auto key=args[i];
            if(key=="--game" || key=="--resource" || key=="--snapshot") {
                if(++i>=args.size())throw std::runtime_error("Missing argument for "+key.toStdString());
                if(key=="--game")game=args[i];else if(key=="--resource")resource=args[i];else snapshot=args[i];
            } else if(key=="--smoke-test")smoke=true;
            else if(key.startsWith('-') || !file.isEmpty())throw std::runtime_error("Unexpected argument: "+key.toStdString());
            else file=key;
        }
        if(!game.isEmpty())window.setInstallation(game);
        if(!resource.isEmpty())window.openResource(resource);
        else if(!file.isEmpty())window.openFile(file);
        else if(smoke)window.loadExample();
        window.show();app.processEvents();
        if(!snapshot.isEmpty() && !window.grab().save(snapshot))throw std::runtime_error("Cannot write screenshot");
        if(smoke || !snapshot.isEmpty())return 0;
        return app.exec();
    } catch(const std::exception& e) {std::cerr<<e.what()<<'\n';return 1;}
}
