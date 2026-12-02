#include "contiki.h"
#include "lib/sensors.h"
#include "dev/button-hal.h"
#include <stdio.h>
#include <stdint.h>

extern const struct sensors_sensor temperature_sensor;

PROCESS(p4_2_process, "Monitor temp y switch");
AUTOSTART_PROCESSES(&p4_2_process);


/* Lee el sensor interno y envia temp_c y temp_F por puerto serie */
static void
enviar_temperaturas(void)
{
  int32_t raw;
  int32_t c_x100, c_ent, c_dec;
  int32_t f_x100, f_ent, f_dec;

  raw = temperature_sensor.value(0);

  c_x100 = raw * 25;
  c_ent = c_x100 / 100;
  c_dec = c_x100 % 100;
  if(c_dec < 0) {
    c_dec = -c_dec;
  }

  f_x100 = (raw * 45) + 3200;
  f_ent = f_x100 / 100;
  f_dec = f_x100 % 100;
  if(f_dec < 0) {
    f_dec = -f_dec;
  }

  printf("temp_c:%d.%02d\n", (int)c_ent, (int)c_dec);
  printf("temp_F:%d.%02d\n", (int)f_ent, (int)f_dec);
}


PROCESS_THREAD(p4_2_process, ev, data)
{
  static struct etimer timer;
  static uint8_t switch_state = 0;

  PROCESS_BEGIN();

  SENSORS_ACTIVATE(temperature_sensor);
  printf("switch:%u\n", switch_state);
  etimer_set(&timer, CLOCK_SECOND * 2);

  while(1) {
    PROCESS_WAIT_EVENT();

    if(ev == PROCESS_EVENT_TIMER && data == &timer) {
      enviar_temperaturas();
      etimer_reset(&timer);
    } else if(ev == button_hal_press_event) {
      /* Conmuta el estado del interruptor en cada pulsacion */
      switch_state = !switch_state;
      printf("switch:%u\n", switch_state);
    }
  }

  SENSORS_DEACTIVATE(temperature_sensor);

  PROCESS_END();
}