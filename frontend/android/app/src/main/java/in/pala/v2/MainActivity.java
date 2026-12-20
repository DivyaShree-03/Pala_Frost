package in.pala.v2;

import android.os.Bundle;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(PalaTtsPlugin.class);
        registerPlugin(PalaLocationPlugin.class);
        super.onCreate(savedInstanceState);
    }
}
