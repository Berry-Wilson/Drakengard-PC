#pragma once

#include <QDialog>
#include <QString>
#include <QStringList>

#include <vector>

class QCheckBox;
class QLabel;
class QLineEdit;
class QProcess;
class QPushButton;
class QVBoxLayout;

// What a release left on this PC, as the launcher knows it.
struct UninstallPaths
{
    QString root;         // the release folder
    QString gameFolder;   // iso_extracted: screenshots, ps2x.ini
    QString saves;        // the memory card folder (mc0, or PS2X_MEMCARD_DIR)
    QString controls;     // controls.ini, or PS2X_CONTROLS
};

// Removes Drakengard from the PC: the release folder, what it used outside it, and the build tools
// the player chooses, after copying the saves to a folder they pick. The launcher can't delete the
// folder it runs from, so tools/uninstall.ps1 does the deleting from Temp once the launcher closes.
class UninstallDialog : public QDialog
{
    Q_OBJECT

public:
    UninstallDialog(const UninstallPaths &paths, QWidget *parent = nullptr);

    // Why `root` can't be uninstalled from here, or nothing when it can.
    static QString notARelease(const QString &root);

private:
    struct Item
    {
        QCheckBox *check;
        QString value; // a path, an environment variable or a build tool's Id
    };

    void addOutsideItems(QVBoxLayout *layout);
    void listBuildTools();
    void onBuildToolsListed();
    QStringList savedThings() const;
    bool copySaves(QString &error);
    bool startRemoving(QString &error);
    void uninstall();

    UninstallPaths m_paths;
    QCheckBox *m_folder = nullptr;
    QLabel *m_folderSize = nullptr;
    std::vector<Item> m_outside;   // paths outside the release folder
    std::vector<Item> m_variables; // PS2X_ environment variables
    std::vector<Item> m_tools;     // build tools
    QCheckBox *m_copySaves = nullptr;
    QLineEdit *m_savesTarget = nullptr;
    QVBoxLayout *m_toolsLayout = nullptr;
    QLabel *m_toolsStatus = nullptr;
    QProcess *m_toolsJob = nullptr;
    QPushButton *m_uninstall = nullptr;
};
