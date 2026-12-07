#pragma once

#include <QObject>
#include <QString>

class QNetworkAccessManager;

// Asks GitHub for the project's latest release and reports it when it is newer than this copy.
// This copy's version is the first line of VERSION.txt in the project folder, which the release
// packer writes (tools/make_release.py --version); a clone without one is never checked. Nothing is
// sent but the request itself, under a generic user agent.
class UpdateChecker : public QObject
{
    Q_OBJECT

public:
    explicit UpdateChecker(QObject *parent = nullptr);

    static QString installedVersion(const QString &projectRoot); // "" when unknown
    // Positive when a is newer than b. Versions are dotted numbers with an optional leading "v".
    static int compareVersions(const QString &a, const QString &b);

    void check(const QString &installed);

signals:
    void updateAvailable(const QString &version, const QString &pageUrl);
    void checkFailed(const QString &reason);

private:
    QNetworkAccessManager *m_network = nullptr;
};
