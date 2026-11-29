#ifndef ADSW100_WEB_SERVER_H
#define ADSW100_WEB_SERVER_H

#include <stdbool.h>
#include <stddef.h>

void WebServer_Init(void);
void WebServer_Service(void);
void WebServer_FormatDiagnostics(char *out, size_t capacity);
bool WebServer_HoldNetworkApply(void);

/* Hook lwIP HTTPD: NO_SYS, stessa proprietà della connessione nel main. */
int WebServer_PostLength(const char *headers, size_t length);
bool WebServer_PostDeferred(const void *connection);
void WebServer_PostClosed(const void *connection);
void httpd_adsw_reply(void *connection, const char *uri);

#endif
