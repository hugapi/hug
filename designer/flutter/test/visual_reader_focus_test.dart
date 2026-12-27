import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/main.dart' show Studio;
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

import 'visual_design_test.dart' show visualSource, create, result;
import 'visual_responsive_test.dart' show click;

void main() {
  for (final (scenario, linked, excluded) in [
    ('manual reader', false, false),
    ('automatic table', true, false),
    ('last writer excluded', true, true),
  ]) {
    testWidgets('Run targets for a zero-input $scenario', (t) async {
      t.view.devicePixelRatio = 1;
      t.view.physicalSize = const Size(1450, 1040);
      addTearDown(t.view.reset);
      final source = visualSource();
      source['results'] = {
        result: {
          'columns': ['title'],
          'copy_columns': <String>[],
          'passive_after': [if (linked) create],
        },
      };
      if (excluded) source['organization']['hidden'].add(create);
      final calls = <String>[];
      await t.pumpWidget(
        Studio(
          request: (r) async {
            calls.add(r['op']);
            return {
              'ok': true,
              'result': {
                'version': 1,
                'targets': <Data>[],
                'adaptive': {'visual': source},
              },
            };
          },
        ),
      );
      await t.pumpAndSettle();
      await click(t, find.widgetWithText(ListTile, 'Activities'));
      expect(find.text('Run from result activities'), findsOneWidget);
      for (final kind in ['tool', 'action']) {
        expect(
          find.text('Run from $kind activities'),
          linked && !excluded ? findsNothing : findsOneWidget,
        );
      }
      expect(find.textContaining('Run from field'), findsNothing);
      expect(calls, ['project']);
    });
  }
}
