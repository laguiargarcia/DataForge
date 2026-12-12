// Copia para www/ o que a página de entrada da casca usa de fora da pasta: o logo de
// ninho/identidade e a Quicksand do npm (um lugar só para cada um; os dois ficam fora do git).
// Roda antes do `cap sync android` (npm run preparar), que leva www/ para dentro do APK.
import { copyFileSync } from 'node:fs';

copyFileSync('../identidade/logo-ninho.svg', 'www/logo-ninho.svg');
for (const peso of ['500', '700']) {
  copyFileSync(`node_modules/@fontsource/quicksand/files/quicksand-latin-${peso}-normal.woff2`, `www/quicksand-${peso}.woff2`);
}
