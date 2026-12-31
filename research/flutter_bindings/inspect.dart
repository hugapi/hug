import 'dart:convert';
import 'dart:io';

import 'package:analyzer/dart/analysis/utilities.dart';
import 'package:analyzer/dart/ast/ast.dart';

void main(List<String> args) {
  final result = <String, Object>{};
  for (final stem in [
    'basic',
    'gesture_detector',
    'transitions',
    'layout_builder',
  ]) {
    final path = '${args.single}/packages/flutter/lib/src/widgets/$stem.dart';
    final unit = parseString(
      content: File(path).readAsStringSync(),
      path: path,
    ).unit;
    for (final type in unit.declarations.whereType<ClassDeclaration>()) {
      final name = type.namePart.typeName.lexeme;
      for (final ctor
          in type.body.members.whereType<ConstructorDeclaration>()) {
        if (ctor.name != null) continue;
        result[name] = {
          for (final p in ctor.parameters.parameters)
            p.name!.lexeme: {
              'required': p.isRequired,
              'named': p.isNamed,
              'source': p.toSource(),
            },
        };
      }
    }
  }
  stdout.writeln(jsonEncode(result));
}
