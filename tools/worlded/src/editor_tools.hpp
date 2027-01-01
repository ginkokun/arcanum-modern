#pragma once
#include <QtWidgets>

namespace worlded {
// Forward the active installation when opening a sibling editor.
inline void launch_editor(QWidget* parent, const QString& name, const QString& game, QStringList arguments={}) {
    auto executable=QCoreApplication::applicationDirPath()+"/"+name;
#ifdef Q_OS_WIN
    executable+=".exe";
#endif
    if (!game.isEmpty()) arguments<<"--game"<<game;
    if (!QProcess::startDetached(executable,arguments))
        QMessageBox::warning(parent,"Cannot open editor","Place "+name+" in the same folder as this editor.");
}
}
