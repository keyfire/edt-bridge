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

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

class MetadataObjectTypesTest {

    @Test
    void resolvesRussianAndEnglishSingularPluralAndPunctuatedForms() {
        assertEquals("ScheduledJob", MetadataObjectTypes.resolve("РегламентноеЗадание"));
        assertEquals("ScheduledJob", MetadataObjectTypes.resolve("Регламентное задание"));
        assertEquals("ScheduledJob", MetadataObjectTypes.resolve("РегламентныеЗадания"));
        assertEquals("ScheduledJob", MetadataObjectTypes.resolve("ScheduledJob"));
        assertEquals("ScheduledJob", MetadataObjectTypes.resolve("ScheduledJobs"));
        assertEquals("Report", MetadataObjectTypes.resolve("Отчёт"));
        assertEquals("Report", MetadataObjectTypes.resolve("Отчёты"));
        assertEquals("HTTPService", MetadataObjectTypes.resolve("HTTP-сервис"));
        assertEquals("BusinessProcess", MetadataObjectTypes.resolve("Бизнес-процесс"));
        assertEquals("CommonModule", MetadataObjectTypes.resolve("Общие модули"));
        assertEquals("InformationRegister", MetadataObjectTypes.resolve("Регистр сведений"));
        assertEquals("EventSubscription", MetadataObjectTypes.resolve("ПодпискаНаСобытие"));
        assertEquals("EventSubscription", MetadataObjectTypes.resolve("Подписки на события"));
        assertEquals("EventSubscription", MetadataObjectTypes.resolve("EventSubscription"));
        assertEquals("FunctionalOption", MetadataObjectTypes.resolve("ФункциональнаяОпция"));
        assertEquals("FunctionalOption", MetadataObjectTypes.resolve("Функциональные опции"));
        assertEquals("FunctionalOption", MetadataObjectTypes.resolve("FunctionalOptions"));
        assertEquals("CommonForm", MetadataObjectTypes.resolve("ОбщаяФорма"));
        assertEquals("CommonForm", MetadataObjectTypes.resolve("Общие формы"));
        assertEquals("CommonForm", MetadataObjectTypes.resolve("CommonForm"));
        assertEquals("CommonCommand", MetadataObjectTypes.resolve("ОбщаяКоманда"));
        assertEquals("CommonCommand", MetadataObjectTypes.resolve("Общие команды"));
        assertEquals("CommonCommand", MetadataObjectTypes.resolve("CommonCommand"));
        assertEquals("CommonCommand", MetadataObjectTypes.resolve("CommonCommands"));
        assertEquals("XDTOPackage", MetadataObjectTypes.resolve("ПакетXDTO"));
        assertEquals("XDTOPackage", MetadataObjectTypes.resolve("Пакеты XDTO"));
        assertEquals("XDTOPackage", MetadataObjectTypes.resolve("XDTOPackages"));
        assertNull(MetadataObjectTypes.resolve("UnknownThing"));
        assertNull(MetadataObjectTypes.resolve(""));
        assertNull(MetadataObjectTypes.resolve(null));
    }

    @Test
    void unknownMessageListsBilingualTypesAndSuggestsNearMiss() {
        String near = MetadataObjectTypes.unknownMessage("ScheduledJb");
        assertTrue(near.contains("did you mean 'ScheduledJob'"), near);
        assertTrue(near.contains("РегламентноеЗадание (ScheduledJob)"), near);
        assertTrue(near.contains("Справочник (Catalog)"), near);

        String far = MetadataObjectTypes.unknownMessage("SomethingUnrelated");
        assertTrue(far.contains("unknown objectType: \"SomethingUnrelated\""), far);
        assertTrue(far.contains("РегламентноеЗадание (ScheduledJob)"), far);
    }
}
