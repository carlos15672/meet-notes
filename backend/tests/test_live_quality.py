"""Regressions from real live captures: speaker echo, misspelled names and second-person tasks."""
import unittest
from unittest.mock import patch

import test_workflow  # noqa: F401 - adds backend/ to sys.path

from analysis_service import analyze_transcript, task_overview
from assignment_rules import addressed_tasks
from live_transcription import remove_echo
from name_matching import name_aliases

KARLA = ("hola Carla te voy a asignar tus dos tareas para el día de mañana en el github del equipo vas a encontrar "
         "el proyecto que te toca ok es el proyecto que se llama estacionamiento entonces lo que vas a hacer son dos "
         "tareas muy sencillas primero vas a ejecutar todo el proyecto del estacionamiento y vas a hacer 5 pruebas. "
         "La primera prueba tiene que ver con la tarifa. Cuarto es revisar el tiempo de cada auto y tu segunda tarea "
         "que vas a hacer es anotar todos esos resultados en una tabla de excel esa tabla de excel me la vas a mandar "
         "a mí por whatsapp")
CARLOS = ("a ver carlos anel vamos a hacer el nuevo diseño de la pantalla para nuestra cafetería primero carlos vas a "
          "hacer el diseño de la parte de afuera ok eso tiene que llevar tres elementos clave. Una vez que tengas los "
          "diseños, los vas a programar en Java y vas a hacer tu rama. La segunda tarea que tienes que hacer Carlos "
          "Annal es la documentación de todo el proyecto, acuérdate que llevan casos de uso, ok?")
JUAN = ("a ver Juanbananas, vas a hacer lo que yo te diga, vas a arreglar el backend del proyecto porque tiene unos "
        "fallos y además vas a diseñar la nueva pantalla. Otra cosa que tienes que ser Juanbananas es que vas a subir "
        "tus archivos al repositorio y además tienes que abrir el pull request, tienes que abrir el pull request de tu rama "
        "para que el dueño del repositorio lo pueda pasar a la rama principal.")
EMPTY = {"resumen": {"temas": [], "acuerdos": [], "conclusiones": []}, "pendientes": [], "por_confirmar": [], "sintesis": None}


def segment(start, end, text):
    return {"inicio": start, "fin": end, "texto": text}


class EchoTests(unittest.TestCase):
    def test_microphone_echo_of_the_call_is_removed(self):
        system = [segment(4.8, 15.1, "a ver carlos anel vamos a hacer el nuevo diseño de la pantalla para nuestra"),
                  segment(15.1, 20.3, "cafetería primero carlos"),
                  segment(10.0, 20.5, "hola Carla te voy a asignar tus dos tareas para el día de mañana en el")]
        microphone = [segment(4.3, 16.3, "Vamos a hacer el diseño de la pantalla para nuestra catedría."),
                      segment(10.2, 12.2, "o la carla, carla")]
        kept, removed = remove_echo(microphone, system)
        self.assertEqual((kept, removed), ([], 2))

    def test_own_voice_is_kept_when_the_call_says_something_else(self):
        system = [segment(0, 6, "el informe ya está listo para revisarlo")]
        microphone = [segment(1, 5, "perfecto, yo me encargo de enviar las capturas mañana"),
                      segment(30, 34, "gracias a todos")]
        kept, removed = remove_echo(microphone, system)
        self.assertEqual(removed, 0)
        self.assertEqual(len(kept), 2)


    def test_reply_right_after_someone_is_not_taken_for_echo(self):
        system = [segment(6, 11, "Hola, yo ya tengo listos los avances del diseño.")]
        reply = segment(12, 16, "Hola, Carlos y Mariana, yo también estoy listo.")
        echo = segment(6.3, 11.2, "Hola yo ya tengo listo los avances de diseño")
        self.assertEqual(remove_echo([reply, echo], system), ([reply], 1))


class NameTests(unittest.TestCase):
    def test_transcribed_spellings_of_the_user_are_found(self):
        self.assertIn("Carla", name_aliases("Karla", KARLA))
        self.assertIn("Juanbananas", name_aliases("Juan bananas", JUAN))
        aliases = name_aliases("Carlos anal", CARLOS)
        for spelling in ("carlos anel", "Carlos Annal", "carlos"):
            self.assertIn(spelling, aliases)

    def test_different_people_are_not_merged(self):
        self.assertEqual(name_aliases("Juan", "Juana enviará el acta."), ["Juan"])
        # A different surname makes a bare first name ambiguous.
        self.assertEqual(name_aliases("Carlos anal", "Carlos Pérez revisa. Carlos va a enviar."), ["Carlos anal"])


class AddressedTaskTests(unittest.TestCase):
    def tasks(self, text, user):
        certain, unsure = addressed_tasks(text, user, name_aliases(user, text))
        return [t["descripcion"] for t in certain], [t["descripcion"] for t in unsure]

    def test_second_person_instructions_next_to_the_name_are_assigned(self):
        certain, unsure = self.tasks(KARLA, "Karla")
        self.assertEqual(certain, ["Ejecutar todo el proyecto del estacionamiento", "Hacer 5 pruebas"])
        # No name in the sentence: proposed, not assigned.
        self.assertEqual(unsure, ["Anotar todos esos resultados en una tabla de excel", "Mandarla a mí por whatsapp"])

    def test_vague_repeated_and_descriptive_phrases_are_not_tasks(self):
        certain, _ = self.tasks(JUAN, "Juan bananas")
        self.assertEqual(certain, ["Arreglar el backend del proyecto", "Diseñar la nueva pantalla",
                                   "Subir tus archivos al repositorio", "Abrir el pull request de tu rama"])

    def test_task_named_after_the_instruction_and_tag_question(self):
        certain, unsure = self.tasks(CARLOS, "Carlos anal")
        self.assertIn("Hacer el diseño de la parte de afuera", certain)
        self.assertIn("Hacer la documentación de todo el proyecto", certain)
        self.assertEqual(unsure, ["Programarlos en Java", "Hacer tu rama"])

    def test_instructions_for_someone_else_are_ignored(self):
        text = "Pedro, vas a revisar el servidor. Tienes que enviar el reporte."
        self.assertEqual(self.tasks(text, "Karla"), ([], []))

    def test_three_people_only_the_users_tasks_are_kept(self):
        text = ("Bueno, empecemos. Juan, vas a preparar la presentación del proyecto para el viernes. "
                "Carlos, vas a revisar la base de datos. Tienes que corregir los errores del login. "
                "mariana vas a diseñar los íconos y Juan va a revisar el presupuesto. "
                "Juan, la tarea que tienes que hacer es la documentación del API, ¿ok? También vas a subir el reporte a Drive. "
                "Juan, vas a hacer lo que te diga. Juan, en la carpeta vas a encontrar el archivo.")
        with patch("analysis_service.availability", return_value={"disponible": True}), \
             patch("analysis_service.infer", return_value=EMPTY):
            result = analyze_transcript({"texto": text, "segmentos": [], "userName": "Juan Valois"})
        self.assertEqual(sorted(t["descripcion"] for t in result["pendientes"]),
                         ["Hacer la documentación del API", "Preparar la presentación del proyecto para el viernes",
                          "Revisar el presupuesto"])
        self.assertEqual([t["descripcion"] for t in result["por_confirmar"]], ["Subir el reporte a Drive"])

    def test_analysis_recovers_tasks_with_a_misspelled_name(self):
        with patch("analysis_service.availability", return_value={"disponible": True}), \
             patch("analysis_service.infer", return_value=EMPTY):
            result = analyze_transcript({"texto": KARLA, "segmentos": [], "userName": "Karla"})
        self.assertEqual([t["descripcion"] for t in result["pendientes"]],
                         ["Ejecutar todo el proyecto del estacionamiento", "Hacer 5 pruebas"])
        self.assertEqual(len(result["por_confirmar"]), 2)
        self.assertNotIn("El nombre indicado no aparece en la transcripción.", " ".join(result["advertencias"]))
        self.assertIn("Se asignaron tareas a Karla: ejecutar todo el proyecto del estacionamiento y hacer 5 pruebas.",
                      result["resumen_general"])

    def test_task_overview_is_empty_without_tasks(self):
        self.assertEqual(task_overview([], [], "Karla"), "")
