import 'package:material_ui/material_ui.dart';

Widget render(Map<String, dynamic> props) => Semantics(
  label: 'Journal currency',
  child: Align(
    alignment: Alignment.centerLeft,
    child: Chip(label: Text('JOURNAL / ${props["currency"]}')),
  ),
);
