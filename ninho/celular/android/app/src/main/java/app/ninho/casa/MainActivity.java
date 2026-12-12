package app.ninho.casa;

import android.os.Bundle;
import androidx.activity.EdgeToEdge;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        registerPlugin(RedePlugin.class);
        super.onCreate(savedInstanceState);
        EdgeToEdge.enable(this);
    }

    // Ao abrir e ao voltar para o ninho, pede ao Tailscale para ligar a rede da casa.
    @Override
    public void onStart() {
        super.onStart();
        Tailscale.conectar(this);
    }
}
