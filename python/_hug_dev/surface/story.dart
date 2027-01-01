import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

/// A single issue, read locally. Selection survives a layout change.
class StoryReader extends StatefulWidget {
  const StoryReader(
    this.entries, {
    super.key,
    required this.breakpoint,
    required this.family,
  });
  final List entries;
  final double breakpoint;
  final String family;
  @override
  State<StoryReader> createState() => _StoryReaderState();
}

class _StoryReaderState extends State<StoryReader> {
  int current = 0;

  void select(int index) {
    setState(() => current = index % widget.entries.length);
  }

  @override
  Widget build(BuildContext context) {
    final entry = widget.entries[current];
    final scheme = Theme.of(context).colorScheme;
    final rule = BorderSide(color: scheme.onSurface);
    return CallbackShortcuts(
      bindings: {
        const SingleActivator(LogicalKeyboardKey.arrowLeft): () =>
            select(current - 1),
        const SingleActivator(LogicalKeyboardKey.arrowRight): () =>
            select(current + 1),
      },
      child: LayoutBuilder(
        builder: (context, bounds) {
          final wide =
              bounds.maxWidth >= widget.breakpoint && bounds.maxWidth >= 740;
          final bodyStyle = TextStyle(
            fontFamily: widget.family,
            fontSize: wide ? 23 : 20,
            height: 1.46,
          );
          final art = Semantics(
            image: true,
            label: entry['alt'],
            child: AspectRatio(
              aspectRatio: wide ? 1.28 : 1.85,
              child: CustomPaint(
                painter: _TidePrint(current, scheme.surface, scheme.onSurface),
              ),
            ),
          );
          final copy = Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            spacing: 18,
            children: [
              for (final String paragraph in entry['paragraphs'])
                SelectableText(paragraph, style: bodyStyle),
            ],
          );
          return Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 1280),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                spacing: wide ? 28 : 18,
                children: [
                  Container(
                    decoration: BoxDecoration(
                      border: Border(top: rule, bottom: rule),
                    ),
                    padding: const EdgeInsets.symmetric(vertical: 8),
                    child: Wrap(
                      spacing: 22,
                      children: [
                        for (final (i, story) in widget.entries.indexed)
                          MergeSemantics(
                            child: Semantics(
                              selected: current == i,
                              child: TextButton(
                                style: TextButton.styleFrom(
                                  foregroundColor: current == i
                                      ? scheme.primary
                                      : scheme.onSurface,
                                  minimumSize: const Size(48, 48),
                                  shape: const RoundedRectangleBorder(),
                                ),
                                onPressed: () => select(i),
                                child: Text(
                                  '${(i + 1).toString().padLeft(2, '0')}   ${story["title"]}',
                                  style: TextStyle(
                                    fontSize: 17,
                                    fontWeight: current == i
                                        ? FontWeight.bold
                                        : FontWeight.normal,
                                    decoration: current == i
                                        ? TextDecoration.underline
                                        : TextDecoration.none,
                                  ),
                                ),
                              ),
                            ),
                          ),
                      ],
                    ),
                  ),
                  Semantics(
                    container: true,
                    header: true,
                    liveRegion: true,
                    child: Text(
                      entry['title'],
                      style: TextStyle(
                        fontFamily: widget.family,
                        fontSize: (bounds.maxWidth * .075).clamp(40.0, 86.0),
                        height: 1.06,
                        letterSpacing: -1.4,
                      ),
                    ),
                  ),
                  if (wide)
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Expanded(child: art),
                        const SizedBox(width: 40),
                        Expanded(child: copy),
                      ],
                    )
                  else ...[
                    art,
                    copy,
                  ],
                ],
              ),
            ),
          );
        },
      ),
    );
  }
}

/// Two-colour relief print with the paper showing through the water.
class _TidePrint extends CustomPainter {
  const _TidePrint(this.index, this.paper, this.ink);
  final int index;
  final Color paper, ink;
  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width, h = size.height;
    final paint = Paint();
    canvas.save();
    canvas.clipRect(Offset.zero & size);
    canvas.drawColor(paper, BlendMode.srcOver);
    final left = index.isOdd;
    canvas.drawCircle(
      Offset(w * (left ? 0.30 : .72), h * (left ? 0.39 : .28)),
      h * .184,
      paint..color = left ? const Color(0xff45865c) : const Color(0xffe3471f),
    );
    // Each band has its own taper. Reverse the current on facing pages.
    if (left) {
      canvas.translate(w, 0);
      canvas.scale(-1, 1);
    }
    for (var i = 0; i < 13; i++) {
      final y = h * (.37 + .061 * i);
      final crest = h * (.27 - .012 * i), thickness = h * (.046 + .001 * i);
      final band = Path()
        ..moveTo(0, y)
        ..cubicTo(w * .38, y - crest, w * .55, y + crest, w, y + h * .072)
        ..lineTo(w, y + h * .072 + thickness * .8)
        ..cubicTo(
          w * .55,
          y + crest + thickness,
          w * .38,
          y - crest + thickness * .75,
          0,
          y + thickness,
        )
        ..close();
      canvas.drawPath(band, paint..color = ink);
    }
    canvas.restore();
  }

  @override
  bool shouldRepaint(_TidePrint old) =>
      index != old.index || paper != old.paper || ink != old.ink;
}
