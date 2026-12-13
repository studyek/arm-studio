"""Pure sequence extracted from RoboticArmController._build_task_commands.
Defaults reproduce upstream DIST -> open -> pickup -> close -> disposal -> open -> rest.
Overrides adapt object names, taught poses and camera distance without changing order.
"""
def build_sorting_sequence(control,distance_key='20',object_class=None,*,opened=100,closed=40,pickup=None,disposal=None,rest=None):
    pickup=pickup or control.get_pickup_command(str(distance_key),object_class)
    if not pickup and str(distance_key)=='20':pickup=control.get_pickup_command('21',object_class)
    if not pickup:return None
    commands=['DIST',f'S5A{int(opened)}',pickup,f'S5A{int(closed)}',disposal or control.get_disposal_command(object_class),f'S5A{int(opened)}']
    final=rest or control.get_return_command()
    if final:commands.append(final)
    return commands
