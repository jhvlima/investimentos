# Portfolio Studio Mobile (Expo + Chrome Custom Tabs)

App React Native / Expo que abre o dashboard publicado em `https://meus-investimentos.streamlit.app` via **Chrome Custom Tabs (`expo-web-browser`)** — compatível com Google OAuth e mantendo o cookie persistente de 30 dias compartilhado com o Chrome do Android (algo que um `WebView` embutido bloqueia ou perde).

> **Pré-requisito de Node:** Expo SDK 58 exige Node 22/24 (`nvm use 24` neste ambiente).

---

## 1. Testar agora no Expo Go (Android e iPhone)

1. Instale **Expo Go** no celular (Google Play / App Store).
2. No terminal do computador (mesmo Wi-Fi do celular):
   ```bash
   nvm use 24
   cd mobile
   npm install   # apenas se acabou de clonar o repo
   npx expo start
   ```
3. Leia o **QR code** no celular pelo **Expo Go** (Android) ou câmera (iPhone).

### Testar apontando para o Streamlit local (opcional)
Se quiser testar contra sua instância local em vez da URL em produção:
```bash
EXPO_PUBLIC_APP_URL="http://SEU-IP-LOCAL:8501" npx expo start
```

---

## 2. Gerar APK instalável grátis no Android (via EAS Build)

Você não precisa de Android Studio instalado nem de conta paga na Google Play.

1. Crie uma conta gratuita em **https://expo.dev**.
2. No terminal, autentique e dispare o build na nuvem do Expo:
   ```bash
   nvm use 24
   cd mobile
   npx eas-cli login
   npx eas-cli build -p android --profile preview
   ```
3. Na primeira execução, confirme a criação do projeto Expo e do Android Keystore gerenciado (pressione `y` quando perguntado).
4. Ao terminar (~5 a 10 min na fila gratuita), o terminal exibirá um **QR code** e um **link direto** para baixar o `.apk` no celular e instalar normalmente.
