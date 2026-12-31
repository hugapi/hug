import 'dart:math' as math;

import 'package:cupertino_ui/cupertino_ui.dart' show CupertinoIcons;
import 'package:material_ui/material_ui.dart';

Widget buildComponent(
  Map<String, dynamic> values,
  List<Widget> children,
  void Function(Map<String, dynamic>)? change,
) => _Strip(values['level'], change);

class _Strip extends StatefulWidget {
  const _Strip(this.level, this.change);
  final int level;
  final void Function(Map<String, dynamic>)? change;
  @override
  State<_Strip> createState() => _StripState();
}

class _StripState extends State<_Strip> with SingleTickerProviderStateMixin {
  late final AnimationController pulse = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 850),
  )..repeat(reverse: true);
  double? drag;
  @override
  void dispose() {
    pulse.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final value = drag ?? widget.level.toDouble();
    return Column(
      children: [
        const Icon(CupertinoIcons.waveform, color: Color(0xff85efc2)),
        SizedBox(
          height: 100,
          width: double.infinity,
          child: CustomPaint(painter: _Bars(value, pulse)),
        ),
        Slider(
          value: value,
          max: 100,
          label: '${value.round()}%',
          divisions: 100,
          activeColor: const Color(0xff85efc2),
          inactiveColor: const Color(0xff36514e),
          semanticFormatterCallback: (n) => 'Level ${n.round()} percent',
          onChanged: widget.change == null
              ? null
              : (n) => setState(() => drag = n),
          onChangeEnd: (n) {
            setState(() => drag = null);
            widget.change?.call({'level': n.round()});
          },
        ),
      ],
    );
  }
}

class _Bars extends CustomPainter {
  _Bars(this.level, this.pulse) : super(repaint: pulse);
  final double level;
  final Animation<double> pulse;
  @override
  void paint(Canvas canvas, Size size) {
    final step = size.width / 32;
    final paint = Paint();
    for (int i = 0; i < 32; i++) {
      final energy = 0.5 + 0.5 * math.sin(i * 1.3 + pulse.value * 3);
      final h = (.2 + energy * .72) * size.height;
      paint.color = i * 100 >= level * 32
          ? const Color(0xff304043)
          : i > 25
          ? const Color(0xffffb76d)
          : const Color(0xff85efc2);
      canvas.drawRRect(
        RRect.fromRectAndRadius(
          Rect.fromCenter(
            center: Offset(step * (i + .5), size.height / 2),
            width: step * .55,
            height: h,
          ),
          const Radius.circular(4),
        ),
        paint,
      );
    }
  }

  @override
  bool shouldRepaint(_Bars old) => level != old.level || pulse != old.pulse;
}
