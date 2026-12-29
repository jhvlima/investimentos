import { StatusBar } from 'expo-status-bar';
import * as WebBrowser from 'expo-web-browser';
import React, { useCallback, useEffect, useState } from 'react';
import {
  ActivityIndicator,
  Linking,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { SafeAreaProvider, SafeAreaView } from 'react-native-safe-area-context';

const APP_URL =
  process.env.EXPO_PUBLIC_APP_URL || 'https://meus-investimentos.streamlit.app';

function PortfolioLauncherScreen() {
  const [opening, setOpening] = useState(false);
  const [errorMessage, setErrorMessage] = useState('');

  const openDashboard = useCallback(async () => {
    setErrorMessage('');
    setOpening(true);
    try {
      await WebBrowser.openBrowserAsync(APP_URL, {
        toolbarColor: '#0F766E',
        secondaryToolbarColor: '#F8FAFC',
        controlsColor: '#FFFFFF',
        showTitle: true,
        enableBarCollapsing: true,
        createTask: false,
      });
    } catch {
      setErrorMessage(
        'Não foi possível abrir o Chrome Custom Tab. Use o botão abaixo para abrir no navegador padrão.',
      );
    } finally {
      setOpening(false);
    }
  }, []);

  const openExternalBrowser = useCallback(async () => {
    setErrorMessage('');
    try {
      await Linking.openURL(APP_URL);
    } catch {
      setErrorMessage('Não foi possível abrir o navegador neste dispositivo.');
    }
  }, []);

  useEffect(() => {
    if (Platform.OS === 'android') {
      WebBrowser.warmUpAsync().catch(() => {});
    }
    void openDashboard();

    return () => {
      if (Platform.OS === 'android') {
        WebBrowser.coolDownAsync().catch(() => {});
      }
    };
  }, [openDashboard]);

  return (
    <SafeAreaView style={styles.container} edges={['top', 'bottom']}>
      <StatusBar style="dark" />

      <View style={styles.content}>
        <View style={styles.card}>
          <View style={styles.badge}>
            <Text style={styles.badgeText}>PS</Text>
          </View>

          <Text style={styles.title}>Portfolio Studio</Text>
          <Text style={styles.subtitle}>
            Seus investimentos e controle financeiro com login Google persistente
          </Text>

          {errorMessage ? (
            <View style={styles.errorBox}>
              <Text style={styles.errorText}>{errorMessage}</Text>
            </View>
          ) : null}

          <Pressable
            style={[styles.primaryButton, opening && styles.buttonDisabled]}
            onPress={() => {
              void openDashboard();
            }}
            disabled={opening}
          >
            {opening ? (
              <ActivityIndicator size="small" color="#FFFFFF" />
            ) : (
              <Text style={styles.primaryLabel}>Abrir Portfolio Studio</Text>
            )}
          </Pressable>

          <Pressable
            style={styles.secondaryButton}
            onPress={() => {
              void openExternalBrowser();
            }}
          >
            <Text style={styles.secondaryLabel}>Abrir no navegador</Text>
          </Pressable>
        </View>
      </View>
    </SafeAreaView>
  );
}

export default function App() {
  return (
    <SafeAreaProvider>
      <PortfolioLauncherScreen />
    </SafeAreaProvider>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#F8FAFC',
  },
  content: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    padding: 24,
  },
  card: {
    width: '100%',
    maxWidth: 360,
    backgroundColor: '#FFFFFF',
    borderRadius: 20,
    padding: 28,
    borderWidth: 1,
    borderColor: '#E2E8F0',
    alignItems: 'center',
  },
  badge: {
    width: 60,
    height: 60,
    borderRadius: 16,
    backgroundColor: '#0F766E',
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 18,
  },
  badgeText: {
    color: '#FFFFFF',
    fontSize: 22,
    fontWeight: '700',
    letterSpacing: 0.5,
  },
  title: {
    fontSize: 22,
    fontWeight: '700',
    color: '#0F172A',
    marginBottom: 8,
    textAlign: 'center',
  },
  subtitle: {
    fontSize: 14,
    lineHeight: 20,
    color: '#475569',
    textAlign: 'center',
    marginBottom: 24,
  },
  errorBox: {
    width: '100%',
    backgroundColor: '#FEF2F2',
    borderWidth: 1,
    borderColor: '#FECACA',
    borderRadius: 12,
    padding: 12,
    marginBottom: 16,
  },
  errorText: {
    fontSize: 13,
    lineHeight: 18,
    color: '#991B1B',
    textAlign: 'center',
  },
  primaryButton: {
    width: '100%',
    backgroundColor: '#0F766E',
    paddingVertical: 14,
    paddingHorizontal: 20,
    borderRadius: 12,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 10,
    minHeight: 48,
  },
  buttonDisabled: {
    opacity: 0.75,
  },
  primaryLabel: {
    color: '#FFFFFF',
    fontSize: 15,
    fontWeight: '600',
  },
  secondaryButton: {
    width: '100%',
    backgroundColor: '#F8FAFC',
    borderWidth: 1,
    borderColor: '#CBD5E1',
    paddingVertical: 13,
    paddingHorizontal: 20,
    borderRadius: 12,
    alignItems: 'center',
    justifyContent: 'center',
    minHeight: 46,
  },
  secondaryLabel: {
    color: '#0F172A',
    fontSize: 14,
    fontWeight: '600',
  },
});
