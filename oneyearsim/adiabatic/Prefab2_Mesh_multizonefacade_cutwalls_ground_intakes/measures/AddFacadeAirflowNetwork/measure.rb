# Replaces the outdoor-only natural ventilation of the facade and chimney zones with an EnergyPlus
# AirflowNetwork (MultizoneWithoutDistribution), so that wind and buoyancy move air between the zones.
#
# Openings are recognised by zone, size and height (OpenStudio can renumber sub-surface names):
#   0.21 m2 in a facade/chimney zone, touching ANOTHER facade/chimney zone -> zone-to-zone damper
#   0.21 m2 touching its OWN zone      -> internal to one well-mixed zone, not part of the network
#   small opening in a facade zone     -> outdoor facade vent
#   chimney: low non-damper wall opening -> chimney inlet ; opening in the chimney ROOF (or, if there is none,
#            a high wall opening) -> chimney outlet
# All other windows of these zones stay closed.
#
# All OTHER zones: once an AirflowNetwork runs, EnergyPlus ignores every ZoneInfiltration / ZoneVentilation
# object, so their windows join the network too. An EMS program sets each window's opening factor:
#   (window schedule, only while the limits of its former ZoneVentilation object are met)
#   + (calibrated leakage opening of the zone) x (infiltration schedule)
# The leakage openings are in resources/leak_factors.csv (create/update with calibrate_afn_leakage.py).
class AddFacadeAirflowNetwork < OpenStudio::Measure::EnergyPlusMeasure
  FACADE_ZONES = %w[eastbottom easttop southbottom southtop southbottom2 southtop2 easttop2].freeze
  CHIMNEY = 'chimmney'.freeze
  FRONT = 'chimneyfront'.freeze # glass-side cavity of the chimney (own zone, linked to CHIMNEY by paired interzone windows)
  ZONES = (FACADE_ZONES + [CHIMNEY, FRONT]).freeze
  DAMPER_AREA = 0.21
  TOL = 0.002

  def name
    'Add Facade Airflow Network'
  end

  def description
    'AirflowNetwork for the four facade zones and the chimney: the dampers connect the zones to each other, ' \
    'with facade vents and chimney inlet/outlet connected to outdoors.'
  end

  def modeler_description
    'Splits the touching exterior walls so that the shared parts become interzone surfaces, creates paired ' \
    'damper openings, removes the ZoneVentilation:WindandStackOpenArea objects of these zones and adds ' \
    'AirflowNetwork objects with DetailedOpening components and surface-average wind pressure coefficients.'
  end

  def arguments(_workspace)
    args = OpenStudio::Measure::OSArgumentVector.new
    [['damper_schedule', 'Zone-to-zone dampers: schedule name', 'Facade damper - always open'],
     ['facade_vent_schedule', 'Outdoor facade vents: schedule name', 'Facade damper - always open'],
     ['inlet_schedule', 'Chimney inlet: schedule name', 'Chimney inlet damper - open Nov-Mar'],
     ['outlet_schedule', 'Chimney outlet: schedule name', 'Chimney outlet damper - open Apr-Oct']].each do |key, label, default|
      a = OpenStudio::Measure::OSArgument.makeStringArgument(key, true)
      a.setDisplayName(label)
      a.setDefaultValue(default)
      args << a
    end
    a = OpenStudio::Measure::OSArgument.makeStringArgument('intake_vent_schedule', false)
    a.setDisplayName('Outdoor intake vents (name starts with "Intake"): schedule name (empty = facade_vent_schedule)')
    a.setDefaultValue('')
    args << a
    a = OpenStudio::Measure::OSArgument.makeStringArgument('extra_intake_vents', false)
    a.setDisplayName('Further outdoor vents that also use intake_vent_schedule: comma-separated names (e.g. "Face 141,Face 146,Face 167")')
    a.setDefaultValue('')
    args << a
    [['discharge_coefficient', 'Discharge coefficient of open openings', 0.6],
     ['closed_flow_coefficient', 'Leakage of a closed damper/vent [kg/s-m at 1 Pa]', 0.0001],
     ['window_discharge_coefficient', 'Discharge coefficient of the windows of the other zones', 0.6],
     ['long_axis_azimuth', 'Azimuth of the building long axis [deg from north, 0-180]', 90.0],
     ['aspect_ratio', 'Building short / long width', 0.48]].each do |key, label, default|
      a = OpenStudio::Measure::OSArgument.makeDoubleArgument(key, true)
      a.setDisplayName(label)
      a.setDefaultValue(default)
      args << a
    end
    a = OpenStudio::Measure::OSArgument.makeBoolArgument('adiabatic_floors', true)
    a.setDisplayName('Facade and chimney floors: adiabatic instead of Ground (18 degC by default, also on raised floors)')
    a.setDefaultValue(true)
    args << a
    args
  end

  # ---------------------------------------------------------------- geometry of vertical axis-aligned rectangles
  def vertices(obj, first)
    vals = (first...obj.numFields).map { |i| obj.getString(i).get }
    vals.reject(&:empty?).map(&:to_f).each_slice(3).to_a
  end

  # normal axis (0 = x, 1 = y), sign of the outward normal, plane coordinate and in-plane extent; nil if not vertical
  def rectangle(pts)
    n = [0.0, 0.0, 0.0]
    pts.each_with_index do |a, i|
      b = pts[(i + 1) % pts.size]
      n[0] += (a[1] - b[1]) * (a[2] + b[2])
      n[1] += (a[2] - b[2]) * (a[0] + b[0])
      n[2] += (a[0] - b[0]) * (a[1] + b[1])
    end
    len = Math.sqrt(n.sum { |c| c * c })
    return nil if len.zero?
    axis = [0, 1].find { |k| (n[k] / len).abs > 0.999 }
    return nil if axis.nil?
    u = pts.map { |p| p[1 - axis] }
    z = pts.map { |p| p[2] }
    { axis: axis, sign: n[axis] > 0 ? 1 : -1, plane: pts[0][axis], u0: u.min, u1: u.max, z0: z.min, z1: z.max }
  end

  def contains?(outer, inner)
    outer[:u0] <= inner[:u0] + TOL && outer[:u1] >= inner[:u1] - TOL &&
      outer[:z0] <= inner[:z0] + TOL && outer[:z1] >= inner[:z1] - TOL
  end

  def overlap?(a, b)
    a[:u0] < b[:u1] - TOL && a[:u1] > b[:u0] + TOL && a[:z0] < b[:z1] - TOL && a[:z1] > b[:z0] + TOL
  end

  # upper-left corner first, counter-clockwise seen from outside (GlobalGeometryRules of the OpenStudio IDF)
  def rect_vertices(r)
    # +1 if the viewer's right (looking at the wall from outside) is the positive in-plane direction
    right = r[:axis] == 0 ? r[:sign] : -r[:sign]
    left_u, right_u = right > 0 ? [r[:u0], r[:u1]] : [r[:u1], r[:u0]]
    [[left_u, r[:z1]], [left_u, r[:z0]], [right_u, r[:z0]], [right_u, r[:z1]]].map do |u, z|
      r[:axis] == 0 ? [r[:plane], u, z] : [u, r[:plane], z]
    end
  end

  # rectangles covering the wall minus the patches
  def remainder(wall, patches)
    zs = ([wall[:z0], wall[:z1]] + patches.flat_map { |p| [p[:z0], p[:z1]] }).uniq.sort
    out = []
    zs.each_cons(2) do |za, zb|
      next if zb - za < TOL
      cuts = patches.select { |p| p[:z0] < zb - TOL && p[:z1] > za + TOL }.sort_by { |p| p[:u0] }
      start = wall[:u0]
      spans = []
      cuts.each do |p|
        spans << [start, p[:u0]] if p[:u0] - start > TOL
        start = p[:u1]
      end
      spans << [start, wall[:u1]] if wall[:u1] - start > TOL
      spans.each do |ua, ub|
        below = out.find { |o| (o[:u0] - ua).abs < TOL && (o[:u1] - ub).abs < TOL && (o[:z1] - za).abs < TOL }
        if below
          below[:z1] = zb
        else
          out << wall.merge(u0: ua, u1: ub, z0: za, z1: zb)
        end
      end
    end
    out
  end

  def add(workspace, type, fields)
    obj = OpenStudio::IdfObject.load("#{type},\n  #{fields.join(",\n  ")};\n")
    raise "could not create #{type} #{fields[0]}" unless obj.is_initialized
    added = workspace.addObject(obj.get)
    raise "could not add #{type} #{fields[0]}" unless added.is_initialized
    added.get
  end

  def objects(workspace, type)
    workspace.getObjectsByType(type.to_IddObjectType).to_a
  end

  def wall_fields(src, name, rect, boundary, partner)
    outdoor = boundary == 'Outdoors'
    [name, 'Wall', src[:cons], src[:zone], src[:space], boundary, partner,
     outdoor ? 'SunExposed' : 'NoSun', outdoor ? 'WindExposed' : 'NoWind', '', ''] + rect_vertices(rect).flatten
  end

  # ---------------------------------------------------------------- other zones (windows + leakage)
  LIMIT_FIELDS = { min_in: 8, max_in: 10, delta: 12, min_out: 14, max_out: 16, wind: 18 }.freeze

  def leak_factors
    file = File.join(__dir__, 'resources', 'leak_factors.csv')
    return {} unless File.exist?(file)
    rows = File.readlines(file).drop(1).map { |l| l.strip.split(',') }.reject(&:empty?)
    rows.map { |zone, factor| [zone, factor.to_f] }.to_h
  end

  def other_zone_windows(workspace, runner)
    windows = []
    objects(workspace, 'ZoneVentilation:WindandStackOpenArea').each do |v|
      zone = v.getString(1).get
      next if ZONES.include?(zone)
      object_name = v.getString(0).get
      limits = {}
      LIMIT_FIELDS.each do |key, i|
        value = v.getString(i).get
        limit_schedule = key == :wind ? '' : v.getString(i + 1).get
        if value.empty? || !limit_schedule.empty?
          runner.registerError("#{object_name}: only constant ventilation limits are supported.")
          return nil
        end
        limits[key] = value.to_f
      end
      windows << { name: object_name.sub('_WindandStackOpenArea', ''), zone: zone, schedule: v.getString(3).get,
                   limits: limits }
    end
    schedules = objects(workspace, 'ZoneInfiltration:DesignFlowRate').map { |o| o.getString(2).get }.uniq
    if schedules.size > 1
      runner.registerError("Infiltration objects with different schedules are not supported: #{schedules}")
      return nil
    end
    windows.sort_by! { |w| [w[:zone], w[:name]] } # same EMS numbering in every translation
    zones = windows.map { |w| w[:zone] }.uniq
    short = zones.select { |z| windows.count { |w| w[:zone] == z } < 2 }
    unless short.empty?
      runner.registerError("AirflowNetwork needs at least two openings per zone; only one in #{short}.")
      return nil
    end
    { windows: windows, zones: zones, infiltration_schedule: schedules.first }
  end

  # v11: the air entering through the facade intakes and the chimney inlet is at ground temperature.
  # EnergyPlus 25.2 crashes when an AirflowNetwork opening uses an OutdoorAir:Node with its own temperature, so the
  # same heat balance is applied with EMS: each zone gets  Q = m_in * cp * (T_ground - T_outdoor)  [W]  for the air
  # that flows IN through each inlet (flows and pressures stay those of the network; humidity is unchanged).
  # Monthly soil temperature at 2 m depth from the EPW header (GROUND TEMPERATURES), same for 2023 and 2024.
  GROUND_T = [21.72, 18.44, 16.05, 14.96, 15.06, 17.02, 19.96, 23.25, 25.89, 27.13, 26.72, 24.78].freeze

  def ground_inlets(workspace, runner, inlets)
    days = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    fields = ['MESH ground temperature 2m', '']
    GROUND_T.each_with_index { |temp, i| fields += ["Through: #{i + 1}/#{days[i]}", 'For: AllDays', 'Until: 24:00', temp] }
    add(workspace, 'Schedule:Compact', fields)
    add(workspace, 'Schedule:Constant', ['MESH ground inlet on', '', 1])

    walls = objects(workspace, 'BuildingSurface:Detailed').map { |s| [s.getString(0).get.upcase, s.getString(4).get] }.to_h # space name (a zone-level load would be split per space and renamed)
    windows = objects(workspace, 'FenestrationSurface:Detailed').map { |w| [w.getString(0).get.upcase, w.getString(3).get] }.to_h
    add(workspace, 'EnergyManagementSystem:Sensor', ['GndT', 'MESH ground temperature 2m', 'Schedule Value'])
    add(workspace, 'EnergyManagementSystem:Sensor', ['GndOutT', 'Environment', 'Site Outdoor Air Drybulb Temperature'])
    program = ['MESH_ground_inlet_program']
    inlets.each_with_index do |name, i|
      zone = walls.fetch(windows.fetch(name.upcase).upcase)
      equip = "Ground inlet heat #{name}"
      add(workspace, 'OtherEquipment', [equip, 'None', zone, 'MESH ground inlet on', 'EquipmentLevel', 0, '', '', 0, 0, 0])
      # linkage node 1 is the zone, node 2 outdoors: node 2 -> node 1 is the air coming in
      add(workspace, 'EnergyManagementSystem:Sensor', ["GndM#{i}", name, 'AFN Linkage Node 2 to Node 1 Mass Flow Rate'])
      add(workspace, 'EnergyManagementSystem:Actuator', ["GndQ#{i}", equip, 'OtherEquipment', 'Power Level'])
      program << "SET GndQ#{i} = GndM#{i} * 1006.0 * (GndT - GndOutT)"
      add(workspace, 'Output:Variable', [equip, 'Other Equipment Total Heating Rate', 'Hourly'])
      add(workspace, 'Output:Variable', [name, 'AFN Linkage Node 2 to Node 1 Mass Flow Rate', 'Hourly'])
    end
    add(workspace, 'EnergyManagementSystem:Program', program)
    add(workspace, 'EnergyManagementSystem:ProgramCallingManager',
        ['MESH ground inlet manager', 'BeginTimestepBeforePredictor', 'MESH_ground_inlet_program'])
    runner.registerInfo("Ground-temperature inlets: #{inlets.join(', ')}")
  end

  def add_other_zones(workspace, runner, other, cd)
    return if other[:windows].empty?
    factors = leak_factors
    missing = other[:zones] - factors.keys
    unless missing.empty?
      runner.registerWarning("No calibrated leakage for #{missing}; using 0.05. Run calibrate_afn_leakage.py.")
    end

    # practically airtight at factor 0: the former model had no extra leakage through closed windows
    add(workspace, 'AirflowNetwork:MultiZone:Component:DetailedOpening',
        ['AFN window opening', 0.000001, 0.65, 'NonPivoted', 0.0, 2,
         0.0, cd, 0.0, 1.0, 0.0,
         1.0, cd, 1.0, 1.0, 0.0])
    other[:zones].each { |zone| add(workspace, 'AirflowNetwork:MultiZone:Zone', [zone, 'Constant']) }
    other[:windows].each do |w|
      add(workspace, 'AirflowNetwork:MultiZone:Surface', [w[:name], 'AFN window opening', '', 1.0, 'Constant'])
    end

    sensor = lambda do |name, key, variable|
      add(workspace, 'EnergyManagementSystem:Sensor', [name, key, variable])
      name
    end
    infil = '0'
    infil = sensor.call('AfnInfilSch', other[:infiltration_schedule], 'Schedule Value') if other[:infiltration_schedule]
    vent_sch = {}
    other[:windows].map { |w| w[:schedule] }.uniq.sort.each_with_index do |s, i|
      vent_sch[s] = sensor.call("AfnVentSch#{i + 1}", s, 'Schedule Value')
    end

    lines = ['SET VentOn = 1'] # calibrate_afn_leakage.py sets this to 0 to measure leakage alone
    other[:zones].each_with_index do |zone, k|
      tz = sensor.call("AfnTz#{k + 1}", zone, 'Zone Mean Air Temperature')
      to = sensor.call("AfnTo#{k + 1}", zone, 'Zone Outdoor Air Drybulb Temperature')
      ws = sensor.call("AfnWs#{k + 1}", zone, 'Zone Outdoor Air Wind Speed')
      lines << "SET Leak#{k + 1} = #{factors.fetch(zone, 0.05).round(6)}"
      groups = other[:windows].select { |w| w[:zone] == zone }.group_by { |w| [w[:schedule], w[:limits]] }
      groups.each_with_index do |((schedule, lim), group), g|
        flag = "Open#{k + 1}x#{g}"
        lines << "SET #{flag} = 0"
        lines << "IF (#{tz} >= #{lim[:min_in]}) && (#{tz} <= #{lim[:max_in]})"
        lines << "IF ((#{tz} - #{to}) >= #{lim[:delta]}) && (#{ws} <= #{lim[:wind]})"
        lines << "IF (#{to} >= #{lim[:min_out]}) && (#{to} <= #{lim[:max_out]})"
        lines << "SET #{flag} = VentOn * #{vent_sch[schedule]}"
        lines << 'ENDIF'
        lines << 'ENDIF'
        lines << 'ENDIF'
        lines << "SET Value#{k + 1}x#{g} = @Min (#{flag} + Leak#{k + 1} * #{infil}) 1.0"
        group.each do |w|
          act = "AfnWindow#{other[:windows].index(w) + 1}"
          add(workspace, 'EnergyManagementSystem:Actuator',
              [act, w[:name], 'AirFlow Network Window/Door Opening', 'Venting Opening Factor'])
          lines << "SET #{act} = Value#{k + 1}x#{g}"
        end
      end
    end
    add(workspace, 'EnergyManagementSystem:Program', ['AfnWindowControl'] + lines)
    add(workspace, 'EnergyManagementSystem:ProgramCallingManager',
        ['AfnWindowControlManager', 'BeginTimestepBeforePredictor', 'AfnWindowControl'])
  end

  def run(workspace, runner, user_arguments)
    super(workspace, runner, user_arguments)
    return false unless runner.validateUserArguments(arguments(workspace), user_arguments)

    sched = {}
    names = %w[Schedule:Year Schedule:Compact Schedule:Constant Schedule:File].flat_map do |t|
      objects(workspace, t).map { |o| o.getString(0).get }
    end
    %w[damper_schedule facade_vent_schedule inlet_schedule outlet_schedule].each do |key|
      sched[key] = runner.getStringArgumentValue(key, user_arguments)
      next if names.include?(sched[key])
      runner.registerError("Schedule '#{sched[key]}' not found.")
      return false
    end
    intake_schedule = runner.getStringArgumentValue('intake_vent_schedule', user_arguments).to_s
    intake_schedule = sched['facade_vent_schedule'] if intake_schedule.empty?
    unless names.include?(intake_schedule)
      runner.registerError("Schedule '#{intake_schedule}' not found.")
      return false
    end
    extra_intake = runner.getStringArgumentValue('extra_intake_vents', user_arguments).to_s.split(',').map(&:strip).reject(&:empty?)
    cd = runner.getDoubleArgumentValue('discharge_coefficient', user_arguments)
    closed = runner.getDoubleArgumentValue('closed_flow_coefficient', user_arguments)
    azimuth = runner.getDoubleArgumentValue('long_axis_azimuth', user_arguments)
    aspect = runner.getDoubleArgumentValue('aspect_ratio', user_arguments)

    unless objects(workspace, 'AirflowNetwork:SimulationControl').empty?
      runner.registerError('The model already has an AirflowNetwork.')
      return false
    end
    rules = objects(workspace, 'GlobalGeometryRules').first
    unless rules && rules.getString(0).get == 'UpperLeftCorner' && rules.getString(1).get.casecmp('Counterclockwise').zero?
      runner.registerError('Unexpected GlobalGeometryRules.')
      return false
    end
    objects(workspace, 'Zone').each do |z|
      next unless ZONES.include?(z.getString(0).get)
      next if (1..4).all? { |i| z.getString(i).get.to_f.zero? }
      runner.registerError('Facade zones with a non-zero origin or rotation are not supported.')
      return false
    end

    # The floors of these zones have the boundary 'Ground' (18 degC all year without a ground temperature object),
    # including floors 2.44 m above the ground. As a heat sink this kept the summer cavities colder than outdoors,
    # which removes the chimney effect.
    if runner.getBoolArgumentValue('adiabatic_floors', user_arguments)
      floors = objects(workspace, 'BuildingSurface:Detailed').select do |s|
        ZONES.include?(s.getString(3).get) && s.getString(1).get == 'Floor' && s.getString(5).get == 'Ground'
      end
      floors.each do |s|
        [[5, 'Adiabatic'], [6, ''], [7, 'NoSun'], [8, 'NoWind']].each { |i, value| s.setString(i, value) }
      end
      runner.registerInfo("#{floors.size} Ground floors of the facade and chimney zones set to Adiabatic.")
    end

    walls = {}
    objects(workspace, 'BuildingSurface:Detailed').each do |s|
      zone = s.getString(3).get
      next unless ZONES.include?(zone) && s.getString(1).get == 'Wall' && s.getString(5).get == 'Outdoors'
      r = rectangle(vertices(s, 11))
      next unless r
      walls[s.getString(0).get] = { obj: s, zone: zone, space: s.getString(4).get, cons: s.getString(2).get, rect: r }
    end

    openings = []
    objects(workspace, 'FenestrationSurface:Detailed').each do |w|
      wall = walls[w.getString(3).get]
      next unless wall
      r = rectangle(vertices(w, 9))
      openings << { obj: w, name: w.getString(0).get, type: w.getString(1).get, cons: w.getString(2).get,
                    wall: w.getString(3).get, zone: wall[:zone], rect: r, area: (r[:u1] - r[:u0]) * (r[:z1] - r[:z0]) }
    end
    damper = ->(o) { (o[:area] - DAMPER_AREA).abs < 0.02 || o[:name] == 'Outtake damper Facade07' } # Facade07 outtake was enlarged

    # opening(s) in the outdoor roof of the chimney
    roofs = objects(workspace, 'BuildingSurface:Detailed').select do |r|
      r.getString(3).get == CHIMNEY && r.getString(1).get == 'Roof' && r.getString(5).get == 'Outdoors'
    end.map { |r| r.getString(0).get }
    roof_openings = objects(workspace, 'FenestrationSurface:Detailed').select { |w| roofs.include?(w.getString(3).get) }

    # ---- zone-to-zone dampers
    links = []
    used = []
    openings.select(&damper).sort_by { |o| o[:name] }.each do |o|
      next if used.include?(o[:name])
      touching = walls.select do |wname, q|
        wname != o[:wall] && q[:rect][:axis] == o[:rect][:axis] && q[:rect][:sign] == -o[:rect][:sign] &&
          (q[:rect][:plane] - o[:rect][:plane]).abs < TOL && contains?(q[:rect], o[:rect])
      end
      if touching.size != 1
        runner.registerError("Damper #{o[:name]} (#{o[:zone]}) touches #{touching.size} facade walls; expected 1.")
        return false
      end
      qname, q = touching.first
      if q[:zone] == o[:zone]
        runner.registerInfo("#{o[:name]}: inside zone #{o[:zone]} (one well-mixed air node), not a network link.")
        next
      end
      twin = openings.find do |t|
        t[:wall] == qname && contains?(t[:rect], o[:rect]) && contains?(o[:rect], t[:rect])
      end
      used << o[:name]
      used << twin[:name] if twin
      p = walls[o[:wall]][:rect]
      patch = { u0: [p[:u0], q[:rect][:u0]].max, u1: [p[:u1], q[:rect][:u1]].min,
                z0: [p[:z0], q[:rect][:z0]].max, z1: [p[:z1], q[:rect][:z1]].min }
      links << { a: o, wall_a: o[:wall], wall_b: qname, zone_b: q[:zone], twin: twin, patch: patch }
    end
    # damper windows that already sit in a pair of interzone walls (e.g. an outtake duct between two spaces that do not
    # touch): both windows exist in the model, only the first of each pair joins the network
    zone_of_wall = {}
    objects(workspace, 'BuildingSurface:Detailed').each do |s|
      zone_of_wall[s.getString(0).get] = [s.getString(3).get, s.getString(5).get]
    end
    window_wall = {}
    objects(workspace, 'FenestrationSurface:Detailed').each { |w| window_wall[w.getString(0).get] = w.getString(3).get }
    presets = []
    objects(workspace, 'FenestrationSurface:Detailed').sort_by { |w| w.getString(0).get }.each do |w|
      zone, boundary = zone_of_wall[w.getString(3).get]
      next unless ZONES.include?(zone) && boundary == 'Surface'
      partner = w.getString(4).get
      next if partner.empty? || partner < w.getString(0).get
      zone_b = (zone_of_wall[window_wall[partner]] || []).first
      next unless ZONES.include?(zone_b) && zone_b != zone
      presets << { name: w.getString(0).get, zone: zone, zone_b: zone_b }
    end
    ZONES.each do |zone|
      next if presets.any? { |p| p[:zone] == zone || p[:zone_b] == zone }
      next if links.any? { |l| l[:a][:zone] == zone || l[:zone_b] == zone }
      runner.registerError("Zone #{zone} has no damper connection to another zone.")
      return false
    end

    # openings to outdoors
    vents = openings.select { |o| FACADE_ZONES.include?(o[:zone]) && o[:area] < 0.1 }.sort_by { |o| o[:name] }
    chimney = openings.select { |o| o[:zone] == CHIMNEY && !damper.call(o) && o[:type] != 'FixedWindow' && o[:area] < 1.0 }
    chimney = chimney.sort_by { |o| o[:rect][:z0] }
    if roof_openings.size == 1
      unless chimney.size == 1 && chimney[0][:rect][:z0] < 1.0
        runner.registerError("Expected one low chimney inlet in the walls, found #{chimney.map { |o| o[:name] }}.")
        return false
      end
      chimney_inlet = chimney[0][:name]
      chimney_outlet = roof_openings[0].getString(0).get
      outlet_what = 'chimney OUTLET (roof)'
    else
      unless roof_openings.empty? && chimney.size == 2 && chimney[0][:rect][:z0] < 1.0 && chimney[1][:rect][:z0] > 5.0
        runner.registerError("Expected one low chimney inlet and one outlet (roof or high wall), found #{chimney.map { |o| o[:name] }} and #{roof_openings.size} roof openings.")
        return false
      end
      chimney_inlet = chimney[0][:name]
      chimney_outlet = chimney[1][:name]
      outlet_what = 'chimney OUTLET (outdoors)'
    end

    # ---- split the touching walls into interzone patches and outdoor remainders
    cuts = Hash.new { |h, k| h[k] = [] }
    links.each_with_index do |l, i|
      cuts[l[:wall_a]] << [i, :a]
      cuts[l[:wall_b]] << [i, :b]
    end
    piece_name = ->(wall, i) { "#{wall} AFN link #{i + 1}" }
    new_parent = {} # window name -> new wall name
    pairs = []      # [new interzone wall object, partner wall name]
    cuts.each do |wname, list|
      wall = walls[wname]
      patches = list.map { |i, _| wall[:rect].merge(links[i][:patch]) }
      if patches.combination(2).any? { |a, b| overlap?(a, b) }
        runner.registerError("Overlapping damper patches on wall #{wname}.")
        return false
      end
      rest = remainder(wall[:rect], patches)
      # decide where every window of this wall goes
      openings.select { |o| o[:wall] == wname }.each do |o|
        link = links.index { |l| l[:a][:name] == o[:name] || (l[:twin] && l[:twin][:name] == o[:name]) }
        if link
          new_parent[o[:name]] = piece_name.call(wname, link)
        else
          home = rest.index { |r| contains?(r, o[:rect]) }
          unless home
            runner.registerError("Window #{o[:name]} does not fit in one piece of wall #{wname}.")
            return false
          end
          new_parent[o[:name]] = "#{wname} AFN outdoor #{home + 1}"
        end
      end
      list.each_with_index do |(i, side), k|
        partner_wall = side == :a ? links[i][:wall_b] : links[i][:wall_a]
        piece = add(workspace, 'BuildingSurface:Detailed',
                    wall_fields(wall, piece_name.call(wname, i), patches[k], 'Surface', ''))
        pairs << [piece, piece_name.call(partner_wall, i)]
      end
      rest.each_with_index do |r, k|
        add(workspace, 'BuildingSurface:Detailed', wall_fields(wall, "#{wname} AFN outdoor #{k + 1}", r, 'Outdoors', ''))
      end
    end
    # the partner can only be referenced once both walls exist
    unless pairs.all? { |piece, partner| piece.setString(6, partner) && piece.getString(6).get == partner }
      runner.registerError('Could not link the interzone walls.')
      return false
    end
    # move the windows to the new walls, then remove the original walls
    cuts.each_key do |wname|
      openings.select { |o| o[:wall] == wname }.each { |o| o[:obj].setString(3, new_parent[o[:name]]) }
    end
    cuts.each_key { |wname| walls[wname][:obj].remove }

    # check that the windows still point at the new walls (removing an object can blank references)
    cuts.each_key do |wname|
      openings.select { |o| o[:wall] == wname }.each do |o|
        o[:obj].setString(3, new_parent[o[:name]]) unless o[:obj].getString(3).get == new_parent[o[:name]]
      end
    end

    network = [] # [window name, schedule, description]
    links.each_with_index do |l, i|
      a = l[:a]
      if l[:twin]
        twin_name = l[:twin][:name]
      else
        twin_name = "#{a[:name]} AFN twin"
        mirrored = a[:rect].merge(sign: -a[:rect][:sign])
        add(workspace, 'FenestrationSurface:Detailed',
            [twin_name, a[:type], a[:cons], piece_name.call(l[:wall_b], i), a[:name],
             '', '', '', ''] + rect_vertices(mirrored).flatten)
      end
      a[:obj].setString(4, twin_name)
      l[:twin][:obj].setString(4, a[:name]) if l[:twin]
      # dampers sit in the outtakes (links to the chimney); other facade links are plain openings
      to_chimney = a[:zone] == CHIMNEY || l[:zone_b] == CHIMNEY
      network << [a[:name], to_chimney ? sched['damper_schedule'] : sched['facade_vent_schedule'],
                  "#{to_chimney ? 'outtake damper' : 'open link'} #{a[:zone]} <-> #{l[:zone_b]}"]
    end

    presets.each do |p|
      to_chimney = p[:zone] == CHIMNEY || p[:zone_b] == CHIMNEY
      network << [p[:name], to_chimney ? sched['damper_schedule'] : sched['facade_vent_schedule'],
                  "#{to_chimney ? 'outtake damper' : 'open link'} #{p[:zone]} <-> #{p[:zone_b]} (interzone walls)"]
    end
    vents.each do |o|
      network << [o[:name], (o[:name].start_with?('Intake') || extra_intake.include?(o[:name])) ? intake_schedule : sched['facade_vent_schedule'], "outdoor vent of #{o[:zone]}"]
    end
    network << [chimney_inlet, sched['inlet_schedule'], 'chimney INLET (outdoors)']
    network << [chimney_outlet, sched['outlet_schedule'], outlet_what]

    # ---- windows and leakage of all other zones (read before their ventilation objects are removed)
    other = other_zone_windows(workspace, runner)
    return false if other.nil?

    # ---- remove the outdoor-only ventilation and add the network
    removed = 0
    objects(workspace, 'ZoneVentilation:WindandStackOpenArea').each do |v|
      v.remove
      removed += 1
    end

    add(workspace, 'AirflowNetwork:SimulationControl',
        ['Facade airflow network', 'MultizoneWithoutDistribution', 'SurfaceAverageCalculation', 'OpeningHeight',
         'LowRise', 500, 'ZeroNodePressures', 0.0001, 0.000001, -0.5, azimuth, aspect])
    ZONES.each { |zone| add(workspace, 'AirflowNetwork:MultiZone:Zone', [zone, 'Constant']) }
    add(workspace, 'AirflowNetwork:MultiZone:Component:DetailedOpening',
        ['AFN damper opening', closed, 0.65, 'NonPivoted', 0.0, 2,
         0.0, cd, 0.0, 1.0, 0.0,
         1.0, cd, 1.0, 1.0, 0.0])
    network.each do |window, schedule, what|
      add(workspace, 'AirflowNetwork:MultiZone:Surface',
          [window, 'AFN damper opening', '', 1.0, 'Constant', '', '', '', '', '', '', schedule])
      runner.registerInfo("#{window}: #{what} -> #{schedule}")
      ['AFN Linkage Node 1 to Node 2 Volume Flow Rate', 'AFN Linkage Node 2 to Node 1 Volume Flow Rate'].each do |var|
        add(workspace, 'Output:Variable', [window, var, 'Hourly'])
      end
    end

    add_other_zones(workspace, runner, other, runner.getDoubleArgumentValue('window_discharge_coefficient', user_arguments))

    ground_inlets(workspace, runner, vents.map { |o| o[:name] } + [chimney_inlet])

    runner.registerFinalCondition("#{other[:windows].size} windows of #{other[:zones].size} other zones; AirflowNetwork: #{links.size} zone-to-zone dampers, #{vents.size} facade vents, " \
                                  "chimney inlet and outlet; removed #{removed} outdoor ventilation objects.")
    true
  end
end

AddFacadeAirflowNetwork.new.registerWithApplication
