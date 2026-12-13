// ESP32-CAM, AI Thinker pin mapping. Arduino ESP32 core 3.x.
// Verify your physical board matches this pin mapping before upload.
#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>
#include "esp_camera.h"
#include "secrets.h"
WebServer server(80);
bool cameraReady=false;
const char LIVE_PAGE[] PROGMEM=R"HTML(
<!doctype html><html lang="vi"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Camera robot</title><style>
body{margin:0;background:#162420;color:#eef7f4;font:17px/1.5 system-ui,sans-serif}
main{max-width:900px;margin:auto;padding:24px}img{width:100%;display:block;background:#080d0b;border-radius:12px;aspect-ratio:4/3;object-fit:contain}
button,a{display:inline-block;padding:12px 20px;margin:12px 8px 0 0;border:0;border-radius:8px;background:#b8f0db;color:#12382b;font:inherit;text-decoration:none;cursor:pointer}
p{color:#c5d8d0}h1{font-size:24px}</style><main><h1>Camera robot</h1>
<img id="view" alt="Anh camera dang duoc cap nhat"><div>
<button id="toggle">Tam dung</button><a href="/capture" target="_blank" rel="noopener">Mo mot anh</a></div>
<p id="status">Dang ket noi...</p><p>Anh tu cap nhat; khong can bam nut tren bo camera. Chi mo mot trang xem khi dang dung giao dien robot.</p></main>
<script>
const view=document.getElementById('view'),status=document.getElementById('status'),toggle=document.getElementById('toggle');
let running=true,timer;
function next(delay=700){clearTimeout(timer);if(running)timer=setTimeout(()=>{view.src='/capture?t='+Date.now()},delay)}
view.onload=()=>{status.textContent='Anh moi nhat: '+new Date().toLocaleTimeString();next()};
view.onerror=()=>{status.textContent='Mat anh, dang thu lai...';next(1500)};
toggle.onclick=()=>{running=!running;toggle.textContent=running?'Tam dung':'Tiep tuc';clearTimeout(timer);if(running)next(0)};
next(0);
</script></html>
)HTML";
void capture(){
  if(!cameraReady){server.send(503,"text/plain","Camera unavailable");return;}
  camera_fb_t *frame=esp_camera_fb_get();
  if(!frame){server.send(503,"text/plain","Capture failed");return;}
  server.sendHeader("Cache-Control","no-store");
  server.setContentLength(frame->len);
  server.send(200,"image/jpeg","");
  WiFiClient client=server.client();
  size_t sent=0;unsigned long start=millis();
  while(sent<frame->len&&client.connected()&&millis()-start<2000){
    size_t count=client.write(frame->buf+sent,min((size_t)2048,frame->len-sent));
    sent+=count;delay(1);
  }
  bool incomplete=sent<frame->len;
  esp_camera_fb_return(frame);
  if(incomplete)client.stop();
}
void setup(){
  Serial.begin(115200);
  camera_config_t c={};
  c.ledc_channel=LEDC_CHANNEL_0;c.ledc_timer=LEDC_TIMER_0;
  c.pin_d0=5;c.pin_d1=18;c.pin_d2=19;c.pin_d3=21;
  c.pin_d4=36;c.pin_d5=39;c.pin_d6=34;c.pin_d7=35;
  c.pin_xclk=0;c.pin_pclk=22;c.pin_vsync=25;c.pin_href=23;
  c.pin_sccb_sda=26;c.pin_sccb_scl=27;c.pin_pwdn=32;c.pin_reset=-1;
  c.xclk_freq_hz=20000000;c.pixel_format=PIXFORMAT_JPEG;
  c.frame_size=FRAMESIZE_VGA;c.jpeg_quality=10;c.fb_count=psramFound()?2:1;
  c.grab_mode=psramFound()?CAMERA_GRAB_LATEST:CAMERA_GRAB_WHEN_EMPTY;
  c.fb_location=psramFound()?CAMERA_FB_IN_PSRAM:CAMERA_FB_IN_DRAM;
  esp_err_t err=esp_camera_init(&c);
  if(err!=ESP_OK){Serial.printf("Camera init failed: 0x%x\n",err);return;}
  sensor_t *sensor=esp_camera_sensor_get();
  Serial.printf("Sensor PID: 0x%04X (OV3660=0x3660)\n",sensor->id.PID);
  if(sensor->id.PID==OV3660_PID)sensor->set_vflip(sensor,1);
  // Neutral colour settings; allow automatic white balance/exposure to settle.
  sensor->set_special_effect(sensor,0);
  sensor->set_whitebal(sensor,1);sensor->set_awb_gain(sensor,1);
  sensor->set_wb_mode(sensor,0);
  sensor->set_exposure_ctrl(sensor,1);sensor->set_gain_ctrl(sensor,1);
  sensor->set_brightness(sensor,0);sensor->set_contrast(sensor,0);
  sensor->set_saturation(sensor,0);
  cameraReady=true;
  WiFi.mode(WIFI_STA);WiFi.begin(WIFI_SSID,WIFI_PASSWORD);WiFi.setSleep(false);
  unsigned long start=millis();
  while(WiFi.status()!=WL_CONNECTED&&millis()-start<30000){delay(250);}
  if(WiFi.status()!=WL_CONNECTED){Serial.println("WiFi failed. Check secrets.h, use 2.4 GHz and reset.");return;}
  Serial.print("Capture URL: http://");Serial.print(WiFi.localIP());Serial.println("/capture");
  Serial.print("Live page: http://");Serial.print(WiFi.localIP());Serial.println("/");
  server.on("/capture",HTTP_GET,capture);
  server.on("/",HTTP_GET,[]{server.sendHeader("Cache-Control","no-store");server.send_P(200,"text/html; charset=utf-8",LIVE_PAGE);});
  server.begin();
}
void loop(){server.handleClient();delay(2);}
