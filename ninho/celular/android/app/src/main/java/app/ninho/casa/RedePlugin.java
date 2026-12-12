package app.ninho.casa;

import android.content.Intent;
import android.provider.Settings;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

/** O que a página de entrada da casca (www/casca.js) pede ao Android: ligar a rede e a tela de VPN. */
@CapacitorPlugin(name = "Rede")
public class RedePlugin extends Plugin {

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
}
