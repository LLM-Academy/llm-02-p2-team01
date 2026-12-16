package app.soomgil;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Intent;
import android.os.Bundle;
import android.print.PrintAttributes;
import android.print.PrintManager;
import android.view.ViewGroup;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import com.getcapacitor.BridgeActivity;

/** 배포된 숨길 사이트를 앱 안에 띄운다(주소는 capacitor.config.json). 웹을 배포하면 앱 화면도 바뀐다. */
public class MainActivity extends BridgeActivity {
    @Override
    public void onCreate(Bundle saved) {
        super.onCreate(saved);
        getSystemService(NotificationManager.class).createNotificationChannel(
                new NotificationChannel("soomgil_alerts", "악취 알림", NotificationManager.IMPORTANCE_HIGH));
        WebView web = getBridge().getWebView();
        // 안드로이드 15부터 화면이 상태바·아래 단추 줄 밑까지 깔려서, 그 안쪽(키보드가 뜨면 그 위)에 둔다
        ViewCompat.setOnApplyWindowInsetsListener(web, (v, insets) -> {
            Insets b = insets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout() | WindowInsetsCompat.Type.ime());
            ViewGroup.MarginLayoutParams lp = (ViewGroup.MarginLayoutParams) v.getLayoutParams();
            lp.setMargins(b.left, b.top, b.right, b.bottom);
            v.setLayoutParams(lp);
            return WindowInsetsCompat.CONSUMED;
        });
        web.addJavascriptInterface(new Object() {
            /** Firebase 설정(google-services.json)을 넣고 빌드했는지. 없이 알림을 등록하면 앱이 꺼진다 */
            @JavascriptInterface
            public boolean hasPush() { return getResources().getIdentifier("google_app_id", "string", getPackageName()) != 0; }

            /** 이 휴대전화에 알림을 바로 띄운다(알림 설정의 시연 알림). 알림을 허용하지 않았으면 안드로이드가 띄우지 않는다 */
            @JavascriptInterface
            public void showAlert(String title, String body) {
                PendingIntent open = PendingIntent.getActivity(MainActivity.this, 0,
                        new Intent(MainActivity.this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
                getSystemService(NotificationManager.class).notify(1, new Notification.Builder(MainActivity.this, "soomgil_alerts")
                        .setSmallIcon(R.drawable.ic_stat_soomgil).setContentTitle(title).setContentText(body)
                        .setStyle(new Notification.BigTextStyle().bigText(body)).setContentIntent(open).setAutoCancel(true).build());
            }

            /** 웹뷰에는 window.print 가 없어서 안드로이드 인쇄 창(PDF로 저장)을 연다 */
            @JavascriptInterface
            public void print() {
                runOnUiThread(() -> getSystemService(PrintManager.class).print("숨길",
                        web.createPrintDocumentAdapter("숨길"), new PrintAttributes.Builder().build()));
            }
        }, "SoomgilApp");
    }
}
