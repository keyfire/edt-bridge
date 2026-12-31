/*
 * edt-bridge - a 1C:EDT bridge that exposes the live EDT model over MCP.
 * Copyright 2026 edt-bridge contributors.
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */
package io.github.keyfire.edtbridge.core;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * Bilingual Russian/English metadata object type resolution for {@code edt_create_object}
 * and FQN prefix normalization.
 *
 * <p>Accepts Russian singular and plural names, English MdClass singular and plural names,
 * spaces, hyphens, underscores and the Russian letter {@code ё} (normalized to {@code е}).
 * Pure string work kept in {@code core} so it can be unit-tested without EDT.
 */
public final class MetadataObjectTypes {

    /** Canonical (Russian singular, English MdClass) pairs in display order. */
    public record Kind(String russian, String english, String russianPlural, String englishPlural) { }

    public static final List<Kind> KINDS = List.of(
            new Kind("Справочник", "Catalog", "Справочники", "Catalogs"),
            new Kind("Документ", "Document", "Документы", "Documents"),
            new Kind("Перечисление", "Enum", "Перечисления", "Enums"),
            new Kind("РегистрСведений", "InformationRegister", "РегистрыСведений", "InformationRegisters"),
            new Kind("РегистрНакопления", "AccumulationRegister", "РегистрыНакопления", "AccumulationRegisters"),
            new Kind("РегистрБухгалтерии", "AccountingRegister", "РегистрыБухгалтерии", "AccountingRegisters"),
            new Kind("РегистрРасчета", "CalculationRegister", "РегистрыРасчета", "CalculationRegisters"),
            new Kind("Отчет", "Report", "Отчеты", "Reports"),
            new Kind("Обработка", "DataProcessor", "Обработки", "DataProcessors"),
            new Kind("ПланВидовХарактеристик", "ChartOfCharacteristicTypes",
                    "ПланыВидовХарактеристик", "ChartsOfCharacteristicTypes"),
            new Kind("ПланСчетов", "ChartOfAccounts", "ПланыСчетов", "ChartsOfAccounts"),
            new Kind("ПланВидовРасчета", "ChartOfCalculationTypes",
                    "ПланыВидовРасчета", "ChartsOfCalculationTypes"),
            new Kind("БизнесПроцесс", "BusinessProcess", "БизнесПроцессы", "BusinessProcesses"),
            new Kind("Задача", "Task", "Задачи", "Tasks"),
            new Kind("ПланОбмена", "ExchangePlan", "ПланыОбмена", "ExchangePlans"),
            new Kind("Константа", "Constant", "Константы", "Constants"),
            new Kind("ОбщийМодуль", "CommonModule", "ОбщиеМодули", "CommonModules"),
            new Kind("Роль", "Role", "Роли", "Roles"),
            new Kind("HTTPСервис", "HTTPService", "HTTPСервисы", "HTTPServices"),
            new Kind("Подсистема", "Subsystem", "Подсистемы", "Subsystems"),
            new Kind("РегламентноеЗадание", "ScheduledJob", "РегламентныеЗадания", "ScheduledJobs"),
            new Kind("ПодпискаНаСобытие", "EventSubscription", "ПодпискиНаСобытия", "EventSubscriptions"),
            new Kind("ФункциональнаяОпция", "FunctionalOption", "ФункциональныеОпции", "FunctionalOptions"),
            new Kind("ОбщаяФорма", "CommonForm", "ОбщиеФормы", "CommonForms"),
            new Kind("ОбщаяКоманда", "CommonCommand", "ОбщиеКоманды", "CommonCommands"),
            new Kind("ПакетXDTO", "XDTOPackage", "ПакетыXDTO", "XDTOPackages"));

    private static final Map<String, String> BY_KEY = buildIndex();

    private MetadataObjectTypes() {
    }

    private static Map<String, String> buildIndex() {
        Map<String, String> index = new LinkedHashMap<>();
        for (Kind kind : KINDS) {
            index.put(normalize(kind.russian()), kind.english());
            index.put(normalize(kind.russianPlural()), kind.english());
            index.put(normalize(kind.english()), kind.english());
            index.put(normalize(kind.englishPlural()), kind.english());
        }
        return Map.copyOf(index);
    }

    /** Resolve a Russian or English metadata object kind to its canonical English MdClass name, or {@code null}. */
    public static String resolve(String objectType) {
        if (objectType == null) {
            return null;
        }
        String key = normalize(objectType);
        return key.isEmpty() ? null : BY_KEY.get(key);
    }

    /** Build an actionable error message for an unrecognized {@code objectType}, listing bilingual pairs. */
    public static String unknownMessage(String objectType) {
        List<String> candidates = new ArrayList<>(KINDS.size() * 2);
        for (Kind kind : KINDS) {
            candidates.add(kind.russian());
            candidates.add(kind.english());
        }
        String suggestion = objectType == null ? null : ArgumentNames.nearest(normalize(objectType), candidates);
        StringBuilder message = new StringBuilder();
        message.append("unknown objectType: \"").append(objectType).append('"');
        if (suggestion != null) {
            String english = resolve(suggestion);
            message.append(" (did you mean '").append(suggestion).append('\'');
            if (english != null && !english.equals(suggestion)) {
                message.append(" / '").append(english).append('\'');
            }
            message.append("?)");
        }
        message.append(" (supported: ");
        for (int i = 0; i < KINDS.size(); i++) {
            if (i > 0) {
                message.append(", ");
            }
            Kind kind = KINDS.get(i);
            message.append(kind.russian()).append(" (").append(kind.english()).append(')');
        }
        message.append(')');
        return message.toString();
    }

    static String normalize(String value) {
        StringBuilder plain = new StringBuilder(value.length());
        for (int i = 0; i < value.length(); i++) {
            char c = Character.toLowerCase(value.charAt(i));
            if (c == '\u0451') { // Cyrillic small letter io -> ie
                c = '\u0435';
            }
            if (Character.isLetterOrDigit(c)) {
                plain.append(c);
            }
        }
        return plain.toString().toLowerCase(Locale.ROOT);
    }
}
