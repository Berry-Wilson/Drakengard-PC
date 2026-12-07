#include "UpdateChecker.h"

#include <QDir>
#include <QFile>
#include <QJsonDocument>
#include <QJsonObject>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QStringList>
#include <QUrl>

#include <algorithm>

namespace
{
    const QString kLatestRelease = "https://api.github.com/repos/Berry-Wilson/Drakengard-PC/releases/latest";
    // Only pages of the project's own releases are offered to the player.
    const QString kReleasePages = "https://github.com/Berry-Wilson/Drakengard-PC/releases/";
    constexpr int kTimeoutMs = 10000;

    QStringList versionParts(QString version)
    {
        version = version.trimmed();
        if (version.startsWith('v') || version.startsWith('V'))
            version.remove(0, 1);
        return version.split('.');
    }
}

UpdateChecker::UpdateChecker(QObject *parent) : QObject(parent), m_network(new QNetworkAccessManager(this))
{
}

QString UpdateChecker::installedVersion(const QString &projectRoot)
{
    if (projectRoot.isEmpty())
        return {};
    QFile file(QDir(projectRoot).filePath("VERSION.txt"));
    if (!file.open(QIODevice::ReadOnly | QIODevice::Text))
        return {};
    return QString::fromUtf8(file.readLine()).trimmed();
}

int UpdateChecker::compareVersions(const QString &a, const QString &b)
{
    const QStringList left = versionParts(a);
    const QStringList right = versionParts(b);
    for (qsizetype i = 0; i < std::max(left.size(), right.size()); ++i)
    {
        const int l = i < left.size() ? left[i].toInt() : 0;
        const int r = i < right.size() ? right[i].toInt() : 0;
        if (l != r)
            return l < r ? -1 : 1;
    }
    return 0;
}

void UpdateChecker::check(const QString &installed)
{
    QNetworkRequest request{QUrl(kLatestRelease)};
    request.setHeader(QNetworkRequest::UserAgentHeader, "DrakengardPC-Launcher");
    request.setRawHeader("Accept", "application/vnd.github+json");
    request.setTransferTimeout(kTimeoutMs);
    QNetworkReply *reply = m_network->get(request);
    connect(reply, &QNetworkReply::finished, this, [this, reply, installed]
            {
                reply->deleteLater();
                if (reply->error() != QNetworkReply::NoError)
                {
                    emit checkFailed(reply->errorString());
                    return;
                }
                const QJsonObject release = QJsonDocument::fromJson(reply->readAll()).object();
                const QString tag = release.value("tag_name").toString();
                QString page = release.value("html_url").toString();
                if (tag.isEmpty())
                {
                    emit checkFailed("GitHub's answer had no release in it");
                    return;
                }
                if (!page.startsWith(kReleasePages))
                    page = kReleasePages + "latest";
                if (compareVersions(tag, installed) > 0)
                    emit updateAvailable(tag, page);
            });
}
