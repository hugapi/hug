part of 'controls.dart';

typedef _ProofImage = ({String label, String text, MemoryImage image});

// Only worker-supplied in-memory thumbnails. Never interpret the result text
// as markup, a path or a URL. Decode once per submission, not on reflow.
List<_ProofImage> _proofImages(Object? images) {
  final result = <_ProofImage>[];
  if (images is! List) return result;
  for (final item in images.take(2)) {
    if (item
        case {
          'label': final String label,
          'text': final String text,
          'png': final String png,
        }
        when png.isNotEmpty && png.length <= 1398104) {
      try {
        result.add((
          label: label,
          text: text,
          image: MemoryImage(base64Decode(png)),
        ));
      } on FormatException {
        // A damaged attachment never obscures the ordinary result.
      }
    }
  }
  return result;
}

class _ImageProof extends StatelessWidget {
  const _ImageProof(this.images);
  final List<_ProofImage> images;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return LayoutBuilder(
      builder: (context, constraints) {
        const gap = 12.0;
        final pair = images.length == 2 && constraints.maxWidth >= 460;
        final width = pair
            ? (constraints.maxWidth - gap) / 2
            : constraints.maxWidth;
        return Wrap(
          spacing: gap,
          runSpacing: gap,
          children: [
            for (final item in images)
              SizedBox(
                width: width,
                child: Material(
                  color: theme.colorScheme.surface,
                  borderRadius: BorderRadius.circular(8),
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Text(item.label, style: theme.textTheme.titleMedium),
                        Text(item.text, style: theme.textTheme.bodyMedium),
                        const SizedBox(height: 8),
                        Image(
                          image: item.image,
                          height: (width * .65).clamp(120, 220),
                          fit: BoxFit.contain,
                          semanticLabel: item.label,
                          errorBuilder: (_, _, _) =>
                              const Text('Image unavailable.'),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
          ],
        );
      },
    );
  }
}
