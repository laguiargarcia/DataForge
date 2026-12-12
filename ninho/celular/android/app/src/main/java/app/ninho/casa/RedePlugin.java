package app.ninho.casa;

import android.content.Intent;
import android.net.Uri;
import android.provider.Settings;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.util.regex.Pattern;

/** O que a página de entrada da casca (www/casca.js) pede ao Android: ligar a rede, a tela de VPN e
 *  qual servidor a WebView pode abrir. */
@CapacitorPlugin(name = "Rede")
public class RedePlugin extends Plugin {

    // Uma máquina da rede privada, o mesmo molde de www/casca.js.
    private static final Pattern MAQUINA_DA_REDE = Pattern.compile("^[a-z0-9-]+\\.[a-z0-9-]+\\.ts\\.net$", Pattern.CASE_INSENSITIVE);

    // O único servidor aberto dentro da casca; qualquer outro endereço vai para o navegador do celular.
    // Sem allowNavigation no capacitor.config.json, a ponte do Capacitor fica só na página da casca.
    private volatile String servidor;

    @PluginMethod
    public void conectar(PluginCall call) {
        JSObject resposta = new JSObject();
        resposta.put("tailscale", Tailscale.conectar(getActivity()));
        call.resolve(resposta);
    }

    /** A tela de VPN do sistema, onde ela liga a "VPN sempre ativa" do Tailscale uma vez. */
    @PluginMethod
    public void abrirVpn(PluginCall call) {
        getActivity().startActivity(new Intent(Settings.ACTION_VPN_SETTINGS));
        call.resolve();
    }

    /** Libera a WebView para o endereço do ninho que a página guardou. */
    @PluginMethod
    public void permitir(PluginCall call) {
        Uri endereco = Uri.parse(call.getString("endereco", ""));
        String host = endereco.getHost();
        if (!"https".equals(endereco.getScheme()) || host == null || !MAQUINA_DA_REDE.matcher(host).matches()) {
            call.reject("não é uma máquina da rede privada");
            return;
        }
        servidor = host;
        call.resolve();
    }

    @Override
    public Boolean shouldOverrideLoad(Uri url) {
        if ("https".equals(url.getScheme()) && url.getHost() != null && url.getHost().equalsIgnoreCase(servidor)) {
            return false;
        }
        return null;
    }
}
