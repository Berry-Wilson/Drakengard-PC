#include "UninstallDialog.h"

#include <QApplication>
#include <QCheckBox>
#include <QCoreApplication>
#include <QDate>
#include <QDateTime>
#include <QDialogButtonBox>
#include <QDir>
#include <QDirIterator>
#include <QFile>
#include <QFileDialog>
#include <QFileInfo>
#include <QGroupBox>
#include <QHBoxLayout>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLabel>
#include <QLineEdit>
#include <QMessageBox>
#include <QPointer>
#include <QProcess>
#include <QPushButton>
#include <QScrollArea>
#include <QSettings>
#include <QStandardPaths>
#include <QVBoxLayout>

#include <algorithm>
#include <thread>

#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>

namespace
{
    QString native(const QString &path)
    {
        return QDir::toNativeSeparators(path);
    }

    QString powershell()
    {
        return QDir(qEnvironmentVariable("WINDIR", "C:\\Windows")).filePath("System32/WindowsPowerShell/v1.0/powershell.exe");
    }

    // `path` is `folder` or inside it.
    bool inside(const QString &path, const QString &folder)
    {
        const QString p = QDir::cleanPath(QFileInfo(path).absoluteFilePath());
        const QString f = QDir::cleanPath(QFileInfo(folder).absoluteFilePath());
        return p.compare(f, Qt::CaseInsensitive) == 0 || p.startsWith(f + "/", Qt::CaseInsensitive);
    }

    QString sizeText(qint64 bytes)
    {
        if (bytes >= 1024LL * 1024 * 1024)
            return QString("%1 GB").arg(bytes / (1024.0 * 1024 * 1024), 0, 'f', 1);
        return QString("%1 MB").arg((bytes + 1024 * 1024 - 1) / (1024 * 1024));
    }

    qint64 folderSize(const QString &folder)
    {
        qint64 total = 0;
        QDirIterator it(folder, QDir::Files | QDir::Hidden | QDir::System, QDirIterator::Subdirectories);
        while (it.hasNext())
        {
            it.next();
            total += it.fileInfo().size();
        }
        return total;
    }

    // Copies a file or a folder; every file is checked for its size afterwards.
    bool copyTree(const QString &from, const QString &to, QString &error)
    {
        const QFileInfo source(from);
        if (source.isFile())
        {
            if (!QFile::copy(from, to) || QFileInfo(to).size() != source.size())
            {
                error = "Couldn't copy " + native(from) + " to " + native(to);
                return false;
            }
            return true;
        }
        if (!QDir().mkpath(to))
        {
            error = "Couldn't make the folder " + native(to);
            return false;
        }
        const QFileInfoList entries = QDir(from).entryInfoList(QDir::Files | QDir::Dirs | QDir::NoDotAndDotDot | QDir::Hidden | QDir::System);
        for (const QFileInfo &entry : entries)
        {
            if (!copyTree(entry.absoluteFilePath(), QDir(to).filePath(entry.fileName()), error))
                return false;
        }
        return true;
    }

    QStringList userPs2xVariables()
    {
        QSettings environment("HKEY_CURRENT_USER\\Environment", QSettings::NativeFormat);
        QStringList names;
        for (const QString &name : environment.childKeys())
        {
            if (name.startsWith("PS2X_", Qt::CaseInsensitive))
                names << name;
        }
        return names;
    }
}

QString UninstallDialog::notARelease(const QString &root)
{
    if (root.isEmpty() || !QFileInfo(root).isDir())
        return "The launcher's folder wasn't found.";
    // The same test as tools/uninstall.ps1, which makes it again before deleting anything.
    for (const QString &name : {"drakengard-launcher.exe", "README.txt", "THIRD_PARTY_NOTICES.txt", "tools/setup_game.py", "tools/uninstall.ps1"})
    {
        if (!QFileInfo::exists(QDir(root).filePath(name)))
            return native(root) + " isn't a Drakengard release folder (it has no " + native(name) + "), so it can't be uninstalled from here.";
    }
    if (QFileInfo::exists(QDir(root).filePath(".git")))
        return native(root) + " is a developer's git checkout, not a release, so it can't be uninstalled from here.";
    return {};
}

UninstallDialog::UninstallDialog(const UninstallPaths &paths, QWidget *parent)
    : QDialog(parent), m_paths(paths)
{
    setWindowTitle("Uninstall Drakengard");
    auto *layout = new QVBoxLayout(this);

    auto *intro = new QLabel("Removes Drakengard from this PC. What is ticked is deleted for good: it doesn't go to the "
                             "Recycle Bin. The launcher closes, and a window shows the deleting as it happens.");
    intro->setWordWrap(true);
    layout->addWidget(intro);

    // ---- Drakengard
    auto *drakengard = new QGroupBox("Drakengard");
    auto *drakengardLayout = new QVBoxLayout(drakengard);
    auto *folderRow = new QHBoxLayout;
    m_folder = new QCheckBox("The Drakengard folder: " + native(paths.root));
    m_folder->setChecked(true);
    m_folder->setToolTip("The game, its build tools, the languages, the settings and the saves in it.");
    m_folderSize = new QLabel("(measuring...)");
    folderRow->addWidget(m_folder);
    folderRow->addWidget(m_folderSize);
    folderRow->addStretch();
    drakengardLayout->addLayout(folderRow);
    addOutsideItems(drakengardLayout);
    layout->addWidget(drakengard);

    QPointer<QLabel> sizeLabel = m_folderSize;
    std::thread([sizeLabel, root = paths.root]
                {
                    const qint64 bytes = folderSize(root);
                    QMetaObject::invokeMethod(qApp, [sizeLabel, bytes]
                                              {
                                                  if (sizeLabel)
                                                      sizeLabel->setText("(" + sizeText(bytes) + ")");
                                              });
                })
        .detach();

    // ---- Saves
    auto *saves = new QGroupBox("Keep");
    auto *savesLayout = new QVBoxLayout(saves);
    const QStringList things = savedThings();
    m_copySaves = new QCheckBox("Copy the saves, screenshots and settings first, to this folder:");
    m_copySaves->setChecked(!things.isEmpty());
    m_copySaves->setEnabled(!things.isEmpty());
    QStringList names;
    for (const QString &thing : things)
        names << QFileInfo(thing).fileName();
    m_copySaves->setToolTip(things.isEmpty() ? "There are no saves, screenshots or settings yet." : "Copies " + names.join(", ") + ".");
    savesLayout->addWidget(m_copySaves);
    const QString documents = QStandardPaths::writableLocation(QStandardPaths::DocumentsLocation);
    m_savesTarget = new QLineEdit(native(QDir(documents).filePath("Drakengard saves " + QDate::currentDate().toString("yyyy-MM-dd"))));
    auto *browse = new QPushButton("Browse...");
    connect(browse, &QPushButton::clicked, this, [this]
            {
                const QString folder = QFileDialog::getExistingDirectory(this, "Copy the saves to", m_savesTarget->text());
                if (!folder.isEmpty())
                    m_savesTarget->setText(native(folder));
            });
    connect(m_copySaves, &QCheckBox::toggled, m_savesTarget, &QWidget::setEnabled);
    connect(m_copySaves, &QCheckBox::toggled, browse, &QWidget::setEnabled);
    m_savesTarget->setEnabled(m_copySaves->isChecked());
    browse->setEnabled(m_copySaves->isChecked());
    auto *targetRow = new QHBoxLayout;
    targetRow->addWidget(m_savesTarget, 1);
    targetRow->addWidget(browse);
    savesLayout->addLayout(targetRow);
    layout->addWidget(saves);

    // ---- Build tools
    auto *tools = new QGroupBox("Build tools installed on this PC");
    auto *toolsOuter = new QVBoxLayout(tools);
    auto *toolsIntro = new QLabel("These aren't part of Drakengard: they were installed on their own, and other programs may "
                                  "need them. Drakengard's own build tools are in its folder. Tick only what you want gone; "
                                  "Windows asks for administrator rights to remove them.");
    toolsIntro->setWordWrap(true);
    toolsOuter->addWidget(toolsIntro);
    m_toolsStatus = new QLabel("Looking for them...");
    toolsOuter->addWidget(m_toolsStatus);
    auto *toolsList = new QWidget;
    m_toolsLayout = new QVBoxLayout(toolsList);
    m_toolsLayout->setContentsMargins(0, 0, 0, 0);
    auto *scroll = new QScrollArea;
    scroll->setWidget(toolsList);
    scroll->setWidgetResizable(true);
    scroll->setFrameShape(QFrame::NoFrame);
    scroll->setMinimumHeight(140);
    toolsOuter->addWidget(scroll, 1);
    layout->addWidget(tools, 1);

    auto *buttons = new QDialogButtonBox;
    m_uninstall = buttons->addButton("Uninstall", QDialogButtonBox::AcceptRole);
    buttons->addButton(QDialogButtonBox::Cancel);
    connect(m_uninstall, &QPushButton::clicked, this, &UninstallDialog::uninstall);
    connect(buttons, &QDialogButtonBox::rejected, this, &QDialog::reject);
    layout->addWidget(buttons);

    resize(720, 640);
    listBuildTools();
}

// The saves folder and controls file can be set to places outside the release (ps2x.ini), and
// PS2X_ variables can be set for the user; those go too, if ticked.
void UninstallDialog::addOutsideItems(QVBoxLayout *layout)
{
    if (!m_paths.saves.isEmpty() && QFileInfo(m_paths.saves).isDir() && !inside(m_paths.saves, m_paths.root))
    {
        // It may be shared with another copy of the game, so it isn't ticked.
        auto *check = new QCheckBox("Your saves folder, set in ps2x.ini: " + native(m_paths.saves));
        layout->addWidget(check);
        m_outside.push_back({check, m_paths.saves});
        const QString backups = m_paths.saves + "-backups";
        if (QFileInfo(backups).isDir())
        {
            auto *backupCheck = new QCheckBox("Its backups: " + native(backups));
            layout->addWidget(backupCheck);
            m_outside.push_back({backupCheck, backups});
        }
    }
    if (!m_paths.controls.isEmpty() && QFileInfo(m_paths.controls).isFile() && !inside(m_paths.controls, m_paths.root))
    {
        auto *check = new QCheckBox("Your controls file, set in ps2x.ini: " + native(m_paths.controls));
        check->setChecked(true);
        layout->addWidget(check);
        m_outside.push_back({check, m_paths.controls});
    }
    for (const QString &name : userPs2xVariables())
    {
        auto *check = new QCheckBox("Your environment variable " + name);
        check->setChecked(true);
        check->setToolTip("A setting for the game, set for your Windows account rather than in ps2x.ini.");
        layout->addWidget(check);
        m_variables.push_back({check, name});
    }
}

void UninstallDialog::listBuildTools()
{
    m_toolsJob = new QProcess(this);
    m_toolsJob->setProgram(powershell());
    m_toolsJob->setArguments({"-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                              native(QDir(m_paths.root).filePath("tools/build_tools.ps1")), "-List"});
    connect(m_toolsJob, &QProcess::finished, this, &UninstallDialog::onBuildToolsListed);
    connect(m_toolsJob, &QProcess::errorOccurred, this, [this](QProcess::ProcessError error)
            {
                if (error == QProcess::FailedToStart)
                    m_toolsStatus->setText("Couldn't look for them: Windows PowerShell didn't start.");
            });
    m_toolsJob->start();
}

void UninstallDialog::onBuildToolsListed()
{
    const QList<QByteArray> lines = m_toolsJob->readAllStandardOutput().split('\n');
    if (m_toolsJob->exitCode() != 0)
    {
        m_toolsStatus->setText("Couldn't look for them: " + QString::fromLocal8Bit(m_toolsJob->readAllStandardError()).trimmed());
        return;
    }
    for (const QByteArray &line : lines)
    {
        const QJsonObject item = QJsonDocument::fromJson(line.trimmed()).object();
        const QString id = item.value("Id").toString();
        if (id.isEmpty())
            continue;
        QString text = item.value("Kind").toString() + ": " + item.value("Name").toString();
        auto *check = new QCheckBox(text);
        if (const QString detail = item.value("Detail").toString(); !detail.isEmpty())
            check->setToolTip(detail);
        m_toolsLayout->addWidget(check);
        m_tools.push_back({check, id});
    }
    m_toolsLayout->addStretch();
    m_toolsStatus->setText(m_tools.empty() ? "None found." : QString("%1 found, none ticked:").arg(m_tools.size()));
}

// The player's own files: the memory card and its backups, screenshots, ps2x.ini and the controls.
QStringList UninstallDialog::savedThings() const
{
    QStringList things;
    const QStringList candidates = {m_paths.saves, m_paths.saves + "-backups", QDir(m_paths.gameFolder).filePath("screenshots"),
                                    QDir(m_paths.gameFolder).filePath("ps2x.ini"), m_paths.controls};
    for (const QString &path : candidates)
    {
        if (!path.isEmpty() && QFileInfo::exists(path) && !things.contains(path, Qt::CaseInsensitive))
            things << path;
    }
    return things;
}

bool UninstallDialog::copySaves(QString &error)
{
    const QString target = QDir::cleanPath(QDir::fromNativeSeparators(m_savesTarget->text().trimmed()));
    if (target.isEmpty() || QDir::isRelativePath(target))
    {
        error = "Choose a full folder path to copy the saves to.";
        return false;
    }
    if (inside(target, m_paths.root))
    {
        error = "The saves can't be copied into the Drakengard folder, which is deleted. Choose another folder.";
        return false;
    }
    for (const Item &item : m_outside)
    {
        if (item.check->isChecked() && inside(target, item.value))
        {
            error = "The saves can't be copied into " + native(item.value) + ", which is deleted. Choose another folder.";
            return false;
        }
    }
    if (QDir(target).exists() && !QDir(target).isEmpty())
    {
        error = native(target) + " isn't empty. Choose an empty or new folder for the saves.";
        return false;
    }
    for (const QString &thing : savedThings())
    {
        if (!copyTree(thing, QDir(target).filePath(QFileInfo(thing).fileName()), error))
            return false;
    }
    return true;
}

bool UninstallDialog::startRemoving(QString &error)
{
    // The scripts run from a folder of their own in Temp, since the release folder goes.
    const QString work = QDir(QDir::tempPath()).filePath("drakengard-uninstall-" + QDateTime::currentDateTime().toString("yyyyMMdd-HHmmss"));
    if (!QDir().mkpath(work))
    {
        error = "Couldn't make the folder " + native(work);
        return false;
    }
    for (const QString &name : {"uninstall.ps1", "build_tools.ps1"})
    {
        if (!QFile::copy(QDir(m_paths.root).filePath("tools/" + name), QDir(work).filePath(name)))
        {
            error = "Couldn't copy tools\\" + name + " to " + native(work);
            return false;
        }
    }

    QJsonObject plan;
    plan["Folder"] = m_folder->isChecked() ? native(m_paths.root) : QString();
    plan["LauncherPid"] = static_cast<qint64>(QCoreApplication::applicationPid());
    QJsonArray paths, variables, tools;
    for (const Item &item : m_outside)
        if (item.check->isChecked())
            paths.append(native(item.value));
    for (const Item &item : m_variables)
        if (item.check->isChecked())
            variables.append(item.value);
    for (const Item &item : m_tools)
        if (item.check->isChecked())
            tools.append(item.value);
    plan["Paths"] = paths;
    plan["Variables"] = variables;
    plan["BuildTools"] = tools;
    plan["SavesCopy"] = m_copySaves->isChecked() ? m_savesTarget->text().trimmed() : QString();
    QFile file(QDir(work).filePath("plan.json"));
    if (!file.open(QIODevice::WriteOnly) || file.write(QJsonDocument(plan).toJson()) < 0)
    {
        error = "Couldn't write " + native(file.fileName());
        return false;
    }
    file.close();

    // In a console window of its own, which stays after the launcher closes.
    QProcess process;
    process.setProgram(powershell());
    process.setArguments({"-NoProfile", "-ExecutionPolicy", "Bypass", "-File", native(QDir(work).filePath("uninstall.ps1")),
                          "-Plan", native(file.fileName())});
    process.setWorkingDirectory(work);
    process.setCreateProcessArgumentsModifier([](QProcess::CreateProcessArguments *args)
                                              { args->flags |= CREATE_NEW_CONSOLE; });
    if (!process.startDetached())
    {
        error = "Couldn't start Windows PowerShell: " + process.errorString();
        return false;
    }
    return true;
}

void UninstallDialog::uninstall()
{
    const bool anyOutside = std::any_of(m_outside.begin(), m_outside.end(), [](const Item &i) { return i.check->isChecked(); });
    const bool anyVariable = std::any_of(m_variables.begin(), m_variables.end(), [](const Item &i) { return i.check->isChecked(); });
    const int toolCount = static_cast<int>(std::count_if(m_tools.begin(), m_tools.end(), [](const Item &i) { return i.check->isChecked(); }));
    if (!m_folder->isChecked() && !anyOutside && !anyVariable && toolCount == 0)
    {
        QMessageBox::information(this, "Uninstall", "Nothing is ticked.");
        return;
    }
    if (m_folder->isChecked())
    {
        if (const QString problem = notARelease(m_paths.root); !problem.isEmpty())
        {
            QMessageBox::warning(this, "Uninstall", problem);
            return;
        }
    }
    if (m_toolsJob->state() != QProcess::NotRunning)
    {
        QMessageBox::information(this, "Uninstall", "Still looking for build tools. Try again in a moment.");
        return;
    }

    QStringList gone;
    if (m_folder->isChecked())
        gone << "The Drakengard folder " + native(m_paths.root) + " " + m_folderSize->text();
    for (const Item &item : m_outside)
        if (item.check->isChecked())
            gone << native(item.value);
    for (const Item &item : m_variables)
        if (item.check->isChecked())
            gone << "The environment variable " + item.value;
    if (toolCount > 0)
        gone << QString("%1 build tool(s)").arg(toolCount);
    QString question = "These are deleted for good, and can't be restored:\n\n- " + gone.join("\n- ") + "\n\n";
    if (m_copySaves->isChecked())
        question += "The saves, screenshots and settings are copied to " + m_savesTarget->text().trimmed() + " first.";
    else if (m_copySaves->isEnabled() && m_folder->isChecked())
        question += "Your saves are NOT copied, so they are deleted too.";
    question += "\n\nUninstall?";
    if (QMessageBox::warning(this, "Uninstall Drakengard", question, QMessageBox::Yes | QMessageBox::Cancel, QMessageBox::Cancel) != QMessageBox::Yes)
        return;

    QString error;
    m_uninstall->setEnabled(false);
    QApplication::setOverrideCursor(Qt::WaitCursor);
    const bool copied = !m_copySaves->isChecked() || copySaves(error);
    const bool started = copied && startRemoving(error);
    QApplication::restoreOverrideCursor();
    if (!started)
    {
        m_uninstall->setEnabled(true);
        QMessageBox::warning(this, "Uninstall", error + "\n\nNothing was deleted.");
        return;
    }
    accept();
}
