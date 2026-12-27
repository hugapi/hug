part of 'application.dart';

/// The approved worker supplies a complete raster, never a file or network URL.
class _MountedImage extends StatefulWidget {
  const _MountedImage(this.node);
  final Data node;

  @override
  State<_MountedImage> createState() => _MountedImageState();
}

class _MountedImageState extends State<_MountedImage> {
  MemoryImage? _image;

  void _decode() {
    final png = widget.node['png'];
    if (png is! String || png.isEmpty || png.length > 1398104) return;
    try {
      _image = MemoryImage(base64Decode(png));
    } on FormatException {
      // An invalid payload gets the same explicit alternative as a missing file.
    }
  }

  @override
  void initState() {
    super.initState();
    _decode();
  }

  @override
  void didUpdateWidget(_MountedImage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.node['png'] != widget.node['png']) {
      _image?.evict();
      _image = null;
      _decode();
    }
  }

  @override
  void dispose() {
    _image?.evict();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final alt = widget.node['alt'] as String;
    final image = _image;
    Widget unavailable() =>
        alt.isEmpty ? const SizedBox.shrink() : Text('Image unavailable. $alt');
    if (image == null) return unavailable();
    return Align(
      alignment: AlignmentDirectional.centerStart,
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 640, maxHeight: 360),
        child: Image(
          image: image,
          fit: BoxFit.contain,
          semanticLabel: alt.isEmpty ? null : alt,
          excludeFromSemantics: alt.isEmpty,
          errorBuilder: (_, _, _) => unavailable(),
        ),
      ),
    );
  }
}
