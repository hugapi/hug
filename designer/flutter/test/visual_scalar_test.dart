import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/main.dart' show Studio;
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

import 'visual_design_test.dart' show visualSource, exportKey, result;
import 'visual_responsive_test.dart' show click, preview;

void main() {
  testWidgets('Only a declared scalar has a selectable output under the form', (
    t,
  ) async {
    t.view.devicePixelRatio = 1;
    t.view.physicalSize = const Size(1450, 1040);
    addTearDown(t.view.reset);
    final calls = <Data>[];
    final source = visualSource();
    final tool = source['tools'][exportKey] as Data;
    tool.addAll(<String, Object>{
      'scalar_result': true,
      'result_label': 'Postage',
      'result_hint': 'In dollars',
    });
    source['design']['blocks'] = <Data>[
      {'kind': 'tool', 'target': exportKey, 'id': 'quote'},
    ];
    await t.pumpWidget(
      Studio(
        request: (r) async {
          calls.add(r);
          expect(r['op'], anyOf('project', 'rescan'));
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
    await t.tap(find.text('Compare'));
    await t.pumpAndSettle();
    expect(find.text('Postage'), findsNWidgets(2));
    expect(find.text('In dollars'), findsNWidgets(2));
    expect(
      find.bySemanticsLabel('Select Export activity result'),
      findsNWidgets(2),
    );
    expect(
      find.bySemanticsLabel('Select Create activity result'),
      findsNothing,
    );
    expect(find.bySemanticsLabel('Select Activities result'), findsNWidgets(2));
    await click(t, find.byKey(const ValueKey('select:1:quote/@result')));
    expect(preview(t).selected, 'quote/@result');
    expect(find.text(' / Result'), findsOneWidget);
    expect(find.text('Run from result export_activity'), findsOneWidget);
    expect(find.text('Run from tool export_activity'), findsNothing);
    expect(find.text('Run from action export_activity'), findsNothing);
    expect(find.textContaining('Run from field'), findsNothing);
    expect(find.text('Edit field'), findsNothing);
    expect(find.text('Edit function'), findsOneWidget);
    expect(calls.map((r) => r['op']), ['project']);
    // A change on disk invalidates the slot. A saved result label alone is
    // never evidence of a supported return type.
    tool['scalar_result'] = false;
    await click(t, find.bySemanticsLabel('Refresh from disk'));
    expect(calls.map((r) => r['op']), ['project', 'rescan']);
    expect(preview(t).selected, isNull);
    expect(find.text('Postage'), findsNothing);
    expect(find.text('Run from result export_activity'), findsNothing);
    expect(find.textContaining('@result'), findsNothing);
    expect(t.takeException(), isNull);
  });

  testWidgets('An unlabelled output is inert, including on a phone', (t) async {
    t.view.devicePixelRatio = 1;
    t.view.physicalSize = const Size(390, 970);
    addTearDown(t.view.reset);
    final source = visualSource();
    source['tools'][exportKey]['scalar_result'] = true;
    source['tools'][exportKey]['fields'] = <Data>[];
    source['tools'][result]['scalar_result'] = false;
    source['design']['blocks'] = <Data>[
      {'kind': 'tool', 'target': exportKey, 'id': 'quote'},
    ];
    await t.pumpWidget(
      Studio(
        request: (r) async {
          expect(r['op'], 'project');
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
    expect(find.text('Result'), findsOneWidget);
    expect(find.text('Shown after submission.'), findsOneWidget);
    await click(t, find.byKey(const ValueKey('select:0:quote/@result')));
    expect(find.text('Run from result export_activity'), findsOneWidget);
    expect(find.textContaining('@result'), findsNothing);
    expect(t.takeException(), isNull);
  });
}
