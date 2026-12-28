import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:material_ui/material_ui.dart';

// The web bridge already exposes the tooltip as the accessible name.
// Linux AT-SPI needs a label on the icon itself.
IconButton resetButton({
  required String tooltip,
  required VoidCallback? onPressed,
  double? size,
  VisualDensity? visualDensity,
}) => IconButton(
  tooltip: tooltip,
  onPressed: onPressed,
  visualDensity: visualDensity,
  icon: Icon(
    Icons.restart_alt,
    size: size,
    semanticLabel: kIsWeb ? null : tooltip,
  ),
);
