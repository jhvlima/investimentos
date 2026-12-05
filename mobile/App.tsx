import { StatusBar } from 'expo-status-bar';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator,
  BackHandler,
  Linking,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { SafeAreaProvider, SafeAreaView } from 'react-native-safe-area-context';
import WebView, { type WebViewNavigation } from 'react-native-webview';

const APP_URL =
  process.env.EXPO_PUBLIC_APP_URL || 'https://meus-investimentos.streamlit.app';

function getAllowedBaseHost(url: string): string {
  const match = /^https?:\/\/([^/:?#]+)/i.exec(url);
  return match ? match[1].toLowerCase() : 'meus-investimentos.streamlit.app';
}

const BASE_HOST = getAllowedBaseHost(APP_URL);

function shouldKeepInsideWebView(url: string): boolean {
  if (!url) return true;
  const lower = url.toLowerCase();
  if (lower === 'about:blank' || lower.startsWith('data:') || lower.startsWith('blob:')) {
    return true;
  }
  const match = /^https?:\/\/([^/:?#]+)/i.exec(lower);
  if (!match) return false;
  const host = match[1];
  return (
    host === BASE_HOST ||
    host.endsWith('.streamlit.app') ||
    host.endsWith('.streamlit.io') ||
    host === 'accounts.google.com'
  );
}

function PortfolioWebViewScreen() {
  const webViewRef = useRef<WebView<{}>>(null);
  const canGoBackRef = useRef(false);
  const [loading, setLoading] = useState(true);
  const [hasError, setHasError] = useState(false);
  const [errorMessage, setErrorMessage] = useState('');

  useEffect(() => {
    if (Platform.OS !== 'android') return;

    const sub = BackHandler.addEventListener('hardwareBackPress', () => {
      if (canGoBackRef.current && webViewRef.current) {
        webViewRef.current.goBack();
        return true;
      }
      return false;
    });

    return () => sub.remove();
  }, []);

  const handleNavigationStateChange = useCallback((navState: WebViewNavigation) => {
    canGoBackRef.current = Boolean(navState.canGoBack);
  }, []);

  const handleShouldStartLoad = useCallback((request: { url: string }) => {
    const url = request?.url || '';
    if (shouldKeepInsideWebView(url)) {
      return true;
    }
    Linking.openURL(url).catch(() => {});
    return false;
  }, []);

  const handleRetry = useCallback(() => {
    setHasError(false);
    setErrorMessage('');
    setLoading(true);
    webViewRef.current?.reload();
  }, []);

  return (
    <SafeAreaView style={styles.container} edges={['top', 'bottom']}>
      <StatusBar style="dark" />

      <View style={styles.webViewWrapper}>
        <WebView<{}>
          ref={webViewRef}
          source={{ uri: APP_URL }}
          style={styles.webView}
          javaScriptEnabled
          domStorageEnabled
          sharedCookiesEnabled
          thirdPartyCookiesEnabled
          pullToRefreshEnabled
          allowsBackForwardNavigationGestures
          allowFileAccess
          originWhitelist={['https://*', 'http://*']}
          onNavigationStateChange={handleNavigationStateChange}
          onShouldStartLoadWithRequest={handleShouldStartLoad}
          onLoadStart={() => {
            setHasError(false);
            setLoading(true);
          }}
          onLoadEnd={() => setLoading(false)}
          onError={(syntheticEvent) => {
            const desc = syntheticEvent.nativeEvent?.description || 'Sem conexão com o servidor.';
            setLoading(false);
            setHasError(true);
            setErrorMessage(desc);
          }}
          onHttpError={(syntheticEvent) => {
            const status = syntheticEvent.nativeEvent?.statusCode;
            if (status && status >= 500) {
              setLoading(false);
              setHasError(true);
              setErrorMessage(`Servidor temporariamente indisponível (HTTP ${status}).`);
            }
          }}
        />

        {loading && !hasError ? (
          <View style={styles.overlay} pointerEvents="none">
            <View style={styles.loadingCard}>
              <ActivityIndicator size="large" color="#0D9488" />
              <Text style={styles.loadingTitle}>Carregando Portfolio Studio…</Text>
              <Text style={styles.loadingHint}>Conectando ao dashboard e Turso Cloud</Text>
            </View>
          </View>
        ) : null}

        {hasError ? (
          <View style={styles.errorOverlay}>
            <View style={styles.errorCard}>
              <Text style={styles.errorTitle}>Não foi possível carregar o app</Text>
              <Text style={styles.errorBody}>
                {errorMessage || 'Verifique sua conexão com a internet e tente novamente.'}
              </Text>
              <Pressable style={styles.retryButton} onPress={handleRetry}>
                <Text style={styles.retryLabel}>Tentar novamente</Text>
              </Pressable>
            </View>
          </View>
        ) : null}
      </View>
    </SafeAreaView>
  );
}

export default function App() {
  return (
    <SafeAreaProvider>
      <PortfolioWebViewScreen />
    </SafeAreaProvider>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#F8FAFC',
  },
  webViewWrapper: {
    flex: 1,
    backgroundColor: '#F8FAFC',
  },
  webView: {
    flex: 1,
    backgroundColor: '#F8FAFC',
  },
  overlay: {
    position: 'absolute',
    top: 0,
    right: 0,
    bottom: 0,
    left: 0,
    backgroundColor: '#F8FAFC',
    alignItems: 'center',
    justifyContent: 'center',
    padding: 24,
  },
  loadingCard: {
    alignItems: 'center',
    gap: 10,
    padding: 24,
    borderRadius: 16,
    backgroundColor: '#FFFFFF',
    borderWidth: 1,
    borderColor: '#E2E8F0',
  },
  loadingTitle: {
    marginTop: 4,
    fontSize: 16,
    fontWeight: '600',
    color: '#0F172A',
  },
  loadingHint: {
    fontSize: 13,
    color: '#64748B',
  },
  errorOverlay: {
    position: 'absolute',
    top: 0,
    right: 0,
    bottom: 0,
    left: 0,
    backgroundColor: '#F8FAFC',
    alignItems: 'center',
    justifyContent: 'center',
    padding: 24,
  },
  errorCard: {
    width: '100%',
    maxWidth: 340,
    backgroundColor: '#FFFFFF',
    borderRadius: 16,
    padding: 24,
    borderWidth: 1,
    borderColor: '#E2E8F0',
    alignItems: 'center',
  },
  errorTitle: {
    fontSize: 17,
    fontWeight: '700',
    color: '#0F172A',
    marginBottom: 8,
    textAlign: 'center',
  },
  errorBody: {
    fontSize: 14,
    color: '#475569',
    textAlign: 'center',
    marginBottom: 20,
    lineHeight: 20,
  },
  retryButton: {
    backgroundColor: '#0D9488',
    paddingHorizontal: 20,
    paddingVertical: 12,
    borderRadius: 10,
  },
  retryLabel: {
    color: '#FFFFFF',
    fontSize: 14,
    fontWeight: '600',
  },
});
