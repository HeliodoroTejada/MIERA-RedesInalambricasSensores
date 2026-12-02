#include "contiki.h"
#include "lib/sensors.h"
#include <stdio.h>
#include <stdint.h>

extern const struct sensors_sensor temperature_sensor;

PROCESS(temp_f_process, "Temperatura Fahrenheit");
AUTOSTART_PROCESSES(&temp_f_process);


PROCESS_THREAD(temp_f_process, ev, data)
{
  static struct etimer timer;
  int32_t temp_raw;
  int32_t temp_f_x100;
  int32_t temp_entero;
  int32_t temp_decimal;

  PROCESS_BEGIN();

  SENSORS_ACTIVATE(temperature_sensor);
  etimer_set(&timer, CLOCK_SECOND * 2);

  while(1) {
    PROCESS_WAIT_EVENT_UNTIL(etimer_expired(&timer));

    /* Lee el sensor en cuartos de grado y lo convierte a formato decimal */
    temp_raw = temperature_sensor.value(0);
    temp_f_x100 = (temp_raw * 45) + 3200;

    temp_entero = temp_f_x100 / 100;
    temp_decimal = temp_f_x100 % 100;
    if(temp_decimal < 0) {
      temp_decimal = -temp_decimal;
    }

    printf("temp_F: %d.%02d\n", (int)temp_entero, (int)temp_decimal);

    etimer_reset(&timer);
  }

  SENSORS_DEACTIVATE(temperature_sensor);

  PROCESS_END();
}
