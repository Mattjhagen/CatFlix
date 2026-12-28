"""MattFlix V2.4 CH 26 -- The Classics.

Animated graphic-novel read-along episodes from public-domain works.
Quotations keep the public-domain translation wording and are labelled with
work, translator and reference.  Connecting narration and dramatic business
are original and are always marked as narration or original dialogue.
"""

from __future__ import annotations

from typing import Tuple

import story
from engine import NAVY, NAVY_CYAN, NAVY_DIM, NAVY_GOLD, NAVY_RED
from story import Actor, DialogueLine, StoryEpisode, StoryScene

JOWETT = "JOWETT"
DODS = "DODS"
BUNYAN = "1678 TEXT"
REPUBLIC = "Plato, Republic, trans. Benjamin Jowett (public domain)"
APOLOGY = "Plato, Apology, trans. Benjamin Jowett (public domain)"
SOPHIST = "Plato, Sophist, trans. Benjamin Jowett (public domain)"
CITY = "Augustine, The City of God, trans. Marcus Dods (public domain)"
PILGRIM = "John Bunyan, The Pilgrim's Progress (public domain, 1678)"


def A(cid: str, name: str, role: str, x: float, *, style: int = NAVY_CYAN,
      elevation: float = 0.0, facing: int = 1, x_to: float = -1.0,
      motion: str = "", label: bool = True, **extra) -> Actor:
    return Actor(cid, name, role, x, style, elevation=elevation, facing=facing,
                 x_to=x_to, motion=motion, label=label)


def Q(speaker: str, text: str, reference: str, source: str, *,
      translation: str = JOWETT, label: str = "", gesture: str = "") -> DialogueLine:
    """A verified public-domain quotation with full provenance."""
    return DialogueLine(speaker, text, kind="quote", reference=reference,
                        source=source, speaker_label=label, gesture=gesture,
                        translation=translation)


def N(text: str, reference: str = "") -> DialogueLine:
    return DialogueLine("narrator", text, kind="narration", reference=reference)


def D(speaker: str, text: str, *, label: str = "", gesture: str = "") -> DialogueLine:
    return DialogueLine(speaker, text, kind="dialogue", speaker_label=label,
                        gesture=gesture)


# ---------------------------------------------------------------------------
# Episode 1 -- Plato's Allegory of the Cave
# ---------------------------------------------------------------------------

_CAVE = StoryEpisode(
    id="allegory-of-the-cave",
    title="Plato's Allegory of the Cave",
    category="PHILOSOPHY",
    summary="Prisoners chained before shadows, a difficult ascent, the sun at last, and the return to a cave that does not want the truth.",
    era="ATHENS, c. 375 BC",
    source_note=REPUBLIC,
    scenes=(
        StoryScene(
            id="the-cave",
            title="The Underground Den",
            backdrop="cave",
            reference="Republic VII, 514a-515c",
            actors=(
                A("narr", "Narrator", "narrator", 0.06, style=NAVY_DIM, label=False),
                A("socrates", "Socrates", "socrates", 0.26, style=NAVY_GOLD, gesture="teach"),
                A("glaucon", "Glaucon", "glaucon", 0.46, style=NAVY_CYAN),
                A("prisoner1", "Prisoner", "prisoner", 0.66, style=NAVY_DIM),
                A("prisoner2", "Prisoner", "prisoner", 0.82, style=NAVY_DIM),
            ),
            lines=(
                N("Socrates and Glaucon sit above the harbour at Athens. The old philosopher proposes a strange image: an underground dwelling, a fire, and a row of prisoners who have never seen daylight."),
                Q("socrates", "And now, I said, let me show in a figure how far our nature is enlightened or unenlightened: --Behold! human beings living in an underground den, which has a mouth open towards the light and reaching all along the den; here they have been from their childhood, and have their legs and necks chained so that they cannot move, and can only see before them, being prevented by the chains from turning round their heads.", "Republic VII, 514a", REPUBLIC, label="SOCRATES", gesture="teach"),
                D("glaucon", "They are prisoners, Socrates, and their prison is a cave. Why do they not simply turn their heads?", label="GLAUCON"),
                Q("socrates", "They are like ourselves. The chains are the opinions they have never questioned, and the cave wall is the only world they know.", "Republic VII, 514b-515c (dramatized transition after Jowett)", REPUBLIC, label="SOCRATES", gesture="point"),
                N("Behind the prisoners a fire burns on a raised ledge. Along the ledge a low wall runs like a screen, and men carry puppets of animals and vessels above it."),
                Q("socrates", "And do you see, I said, men passing along the wall carrying all sorts of vessels, and statues and figures of animals made of wood and stone and various materials, which appear over the wall? Some of them are talking, others silent.", "Republic VII, 514c-515a", REPUBLIC, label="SOCRATES", gesture="point"),
            ),
        ),
        StoryScene(
            id="shadows-on-wall",
            title="The Truth of the Shadows",
            backdrop="cave_turn",
            reference="Republic VII, 515b-c",
            actors=(
                A("narr", "Narrator", "narrator", 0.06, style=NAVY_DIM, label=False),
                A("socrates", "Socrates", "socrates", 0.24, style=NAVY_GOLD, gesture="teach"),
                A("glaucon", "Glaucon", "glaucon", 0.44, style=NAVY_CYAN),
                A("prisoner1", "Prisoner", "prisoner", 0.68, style=NAVY_DIM),
            ),
            lines=(
                N("The fire throws the puppets' shapes onto the wall in front of the prisoners. The shadows move, speak with the carriers' voices, and the prisoners give them names."),
                Q("socrates", "To them, I said, the truth would be literally nothing but the shadows of the images.", "Republic VII, 515c", REPUBLIC, label="SOCRATES", gesture="point"),
                D("prisoner1", "That is a horse passing now, and there a jar, and there a man with a staff. I have known these shapes since I was a child.", label="PRISONER"),
                D("glaucon", "They take the shadows for the whole of reality. They would honour anyone among them who could read those shadows best.", label="GLAUCON"),
                Q("socrates", "Such a prisoner would have no notion of the truth, and if someone told him that what he saw was a shadow of things he had never seen, he would not understand.", "Republic VII, 515c (dramatized summary after Jowett)", REPUBLIC, label="SOCRATES", gesture="teach"),
                N("The fire sputters, and the shadows leap and settle again. Not one prisoner has turned toward the light."),
            ),
        ),
        StoryScene(
            id="the-ascent",
            title="Release and Turning",
            backdrop="cave_ascent",
            reference="Republic VII, 515c-516a",
            actors=(
                A("narr", "Narrator", "narrator", 0.05, style=NAVY_DIM, label=False),
                A("socrates", "Socrates", "socrates", 0.22, style=NAVY_GOLD, gesture="teach"),
                A("freed", "Freed Prisoner", "prisoner", 0.44, style=NAVY_CYAN, gesture="raise"),
                A("glaucon", "Glaucon", "glaucon", 0.66, style=NAVY_DIM),
            ),
            lines=(
                N("Now the allegory turns. A prisoner is loosed from his chains and compelled to stand, turn round, and walk toward the fire and the cave mouth."),
                D("freed", "The light burns my eyes. The shapes on the wall were sharper than these things behind me. Let me look back!", label="FREED PRISONER", gesture="raise"),
                Q("socrates", "At first, when any of them is liberated and compelled suddenly to stand up and turn his neck round and walk and look towards the light, he will suffer sharp pains; the glare will distress him, and he will be unable to see the realities of which in his former state he had seen the shadows.", "Republic VII, 515c-d", REPUBLIC, label="SOCRATES", gesture="teach"),
                D("glaucon", "The ascent itself is a kind of pain. Every step out of the cave asks him to give up something he trusted.", label="GLAUCON"),
                Q("socrates", "And you may further imagine that his instructor is pointing to the objects as they pass and requiring him to name them, --will he not be perplexed? Will he not fancy that the shadows which he formerly saw are truer than the objects which are now shown to him?", "Republic VII, 515d", REPUBLIC, label="SOCRATES", gesture="point"),
                N("The prisoner stumbles upward through the narrow passage. The fire is behind him now, and ahead there is a pale grey light he has no word for."),
            ),
        ),
        StoryScene(
            id="outside-sun",
            title="The Sun at Last",
            backdrop="outside_sun",
            reference="Republic VII, 516a-c",
            actors=(
                A("narr", "Narrator", "narrator", 0.05, style=NAVY_DIM, label=False),
                A("socrates", "Socrates", "socrates", 0.22, style=NAVY_GOLD, gesture="teach"),
                A("freed", "Freed Prisoner", "prisoner", 0.44, style=NAVY_CYAN, elevation=0.08, gesture="raise"),
                A("glaucon", "Glaucon", "glaucon", 0.68, style=NAVY_DIM),
            ),
            lines=(
                Q("socrates", "And first he will see the shadows best, next the reflections of men and other objects in the water, and then the objects themselves; then he will gaze upon the light of the moon and the stars and the spangled heaven; and he will see the sky and the stars by night better than the sun or the light of the sun by day.", "Republic VII, 516a-b", REPUBLIC, label="SOCRATES", gesture="teach"),
                N("Days pass. The freed prisoner learns to look at trees and hills, then at the night sky, and at last he lifts his eyes to the sun itself."),
                Q("socrates", "Last of all he will be able to see the sun, and not mere reflections of him in the water, but he will see him in his own proper place, and not in another; and he will contemplate him as he is.", "Republic VII, 516b", REPUBLIC, label="SOCRATES", gesture="raise"),
                D("freed", "This is the source of the seasons and the years. This gives light to all we see, and it is the cause of everything that appeared in the cave.", label="FREED PRISONER", gesture="raise"),
                Q("socrates", "He will then proceed to argue that this is he who gives the season and the years, and is the guardian of all that is in the visible world, and in a certain way the cause of all things which he and his fellows have been accustomed to behold?", "Republic VII, 516b-c", REPUBLIC, label="SOCRATES", gesture="teach"),
                D("glaucon", "Yes, Socrates. He would first see the sun and then reason about it.", label="GLAUCON"),
            ),
        ),
        StoryScene(
            id="return-cave",
            title="The Return to the Cave",
            backdrop="return_cave",
            reference="Republic VII, 516e-517a",
            actors=(
                A("narr", "Narrator", "narrator", 0.04, style=NAVY_DIM, label=False),
                A("socrates", "Socrates", "socrates", 0.22, style=NAVY_GOLD, gesture="teach"),
                A("freed", "Freed Prisoner", "prisoner", 0.44, style=NAVY_CYAN, gesture="raise"),
                A("prisoner1", "Prisoner", "prisoner", 0.64, style=NAVY_DIM),
                A("glaucon", "Glaucon", "glaucon", 0.82, style=NAVY_DIM),
            ),
            lines=(
                N("The freed prisoner remembers his companions. He goes back down the passage, but his eyes have been changed by the sun."),
                D("freed", "Friends, the wall is not the world. Behind you is a fire, and beyond the fire a road, and beyond the road the open sky.", label="FREED PRISONER", gesture="raise"),
                D("prisoner1", "His eyes are dim and he stumbles over the wall. He cannot even judge the shadows now. Why should we listen to him?", label="PRISONER"),
                Q("socrates", "And if there were a contest, and he had to compete in measuring the shadows with the prisoners who had never moved out of the den, while his sight was still weak, and before his eyes had become steady (and the time which would be needed to acquire this new habit of sight might be very considerable) would he not be ridiculous?", "Republic VII, 516e", REPUBLIC, label="SOCRATES", gesture="teach"),
                D("glaucon", "They would say that his ascent ruined his eyes, and that it is better not to think of going up. And if anyone tried to free them, they would kill him.", label="GLAUCON"),
                Q("socrates", "And the prison-house is the world of sight, the light of the fire is the sun, and you will not misapprehend me if you interpret the journey upwards to be the ascent of the soul into the intellectual world according to my poor belief.", "Republic VII, 517a-b", REPUBLIC, label="SOCRATES", gesture="teach"),
            ),
        ),
        StoryScene(
            id="idea-of-good",
            title="The Idea of the Good",
            backdrop="cave",
            reference="Republic VII, 517b-c",
            actors=(
                A("narr", "Narrator", "narrator", 0.05, style=NAVY_DIM, label=False),
                A("socrates", "Socrates", "socrates", 0.24, style=NAVY_GOLD, gesture="teach"),
                A("glaucon", "Glaucon", "glaucon", 0.50, style=NAVY_CYAN),
                A("prisoner1", "Prisoner", "prisoner", 0.74, style=NAVY_DIM),
            ),
            lines=(
                N("The image opens into a larger claim. The visible world is not the whole of what is; behind it stands what Plato calls the good."),
                Q("socrates", "In the world of knowledge the idea of good appears last of all, and is seen only with an effort; and, when seen, is also inferred to be the universal author of all things beautiful and right, parent of light and of the lord of light in this visible world, and the immediate source of reason and truth in the intellectual.", "Republic VII, 517b-c", REPUBLIC, label="SOCRATES", gesture="teach"),
                D("glaucon", "Then the good is not merely something we desire. It is what makes knowledge and truth possible at all.", label="GLAUCON"),
                Q("socrates", "And this is the power upon which he who would act rationally either in public or private life must have his eye fixed.", "Republic VII, 517c", REPUBLIC, label="SOCRATES", gesture="raise"),
                N("The prisoners in the cave cannot see the fire that lights their wall, let alone the sun. Yet the philosopher who has seen the sun must come back and take part in the common life of the city."),
            ),
        ),
        StoryScene(
            id="cave-reflection",
            title="The Task of the Philosopher",
            backdrop="final_reflection",
            reference="Republic VII, 519c-520e",
            actors=(
                A("narr", "Narrator", "narrator", 0.08, style=NAVY_DIM, label=False),
                A("socrates", "Socrates", "socrates", 0.32, style=NAVY_GOLD, gesture="teach"),
                A("glaucon", "Glaucon", "glaucon", 0.58, style=NAVY_CYAN),
            ),
            lines=(
                N("Socrates closes the image with a question about education. Its purpose is not to pour knowledge into the soul, but to turn the whole person toward the light."),
                Q("socrates", "The object of education is not to put knowledge into the soul which is not there already, but to turn the soul in the right direction, as the eye cannot be turned from darkness to light without the whole body.", "Republic VII, 518c-d (dramatized summary after Jowett)", REPUBLIC, label="SOCRATES", gesture="teach"),
                D("glaucon", "Then the prisoners are not stupid, Socrates. Their sight is sound, but it is turned toward the shadows.", label="GLAUCON"),
                Q("socrates", "And those who have been educated in the cave must go down again among the prisoners and share their labours and honours, for the law does not aim at the happiness of one class alone, but of the whole city.", "Republic VII, 519c-520a (dramatized summary after Jowett)", REPUBLIC, label="SOCRATES", gesture="point"),
                D("socrates", "The story is a mirror, Glaucon. Every soul lives in its own cave until it is turned toward what is.", label="SOCRATES", gesture="raise"),
                N("The scene returns to the firelit wall. The shadows are still moving there, but now the viewer knows what casts them."),
            ),
        ),
    ),
)

# ---------------------------------------------------------------------------
# Episode 2 -- The Trial of Socrates
# ---------------------------------------------------------------------------

_TRIAL = StoryEpisode(
    id="trial-of-socrates",
    title="The Trial of Socrates",
    category="PHILOSOPHY",
    summary="An old man answers his accusers in an Athenian court, refuses to stop questioning, and speaks his last words to the jury.",
    era="ATHENS, 399 BC",
    source_note=APOLOGY,
    scenes=(
        StoryScene(
            id="athens-agora",
            title="The Accusers Speak",
            backdrop="athens_agora",
            reference="Apology 17a-18b",
            actors=(
                A("narr", "Narrator", "narrator", 0.05, style=NAVY_DIM, label=False),
                A("socrates", "Socrates", "socrates", 0.26, style=NAVY_GOLD),
                A("accuser", "Accuser", "citizen", 0.48, style=NAVY_RED, gesture="point"),
                A("glaucon", "Friend", "citizen", 0.70, style=NAVY_CYAN),
            ),
            lines=(
                N("The year is 399 BC. Socrates, seventy years old, stands before a jury of Athenian citizens. His accusers say he corrupts the young and does not honour the gods of the city."),
                Q("socrates", "I do not know, men of Athens, how my accusers affected you; as for me, I was almost carried away in spite of myself, so persuasively did they speak.", "Apology 17a", APOLOGY, label="SOCRATES"),
                D("accuser", "He makes the worse argument appear the stronger. He teaches the young to despise their fathers and the customs of the city.", label="ACCUSER", gesture="point"),
                D("socrates", "I have never been anyone's teacher. I have no school and no fee. I only ask questions of those who claim to know.", label="SOCRATES", gesture="raise"),
                Q("socrates", "And yet, men of Athens, I must speak the truth, and nothing but the truth, in my own plain way; for I am not a practised speaker, and I will not adorn my case with fine words.", "Apology 17b-c (dramatized summary after Jowett)", APOLOGY, label="SOCRATES"),
            ),
        ),
        StoryScene(
            id="the-court",
            title="Before the Jury",
            backdrop="athens_court",
            reference="Apology 18b-21a",
            actors=(
                A("narr", "Narrator", "narrator", 0.05, style=NAVY_DIM, label=False),
                A("socrates", "Socrates", "socrates", 0.26, style=NAVY_GOLD, gesture="teach"),
                A("accuser", "Accuser", "citizen", 0.50, style=NAVY_RED),
                A("jury", "Jury", "citizen", 0.74, style=NAVY_DIM),
            ),
            lines=(
                N("Hundreds of jurors sit on the wooden benches. The accusers have spoken first. Now Socrates must answer the charges that have followed him for years."),
                D("accuser", "He speculates about the heavens and teaches his companions to make the weaker argument defeat the stronger. The city has had enough of his irony.", label="ACCUSER", gesture="point"),
                Q("socrates", "There is a certain widespread prejudice against me, which has nothing to do with the present charge; and it is this prejudice which I must first answer. For many of you have heard that there is a certain Socrates, a wise man, who speculates about the heavens and searches into the earth beneath.", "Apology 18b-c (dramatized summary after Jowett)", APOLOGY, label="SOCRATES"),
                D("socrates", "I have no share in such investigations. Those who repeat these rumours have never heard me teach them, for I have nothing to teach.", label="SOCRATES", gesture="teach"),
                D("jury", "He speaks plainly, at least. Let him answer the charge of impiety.", label="JURY"),
                N("The morning wears on. Socrates reminds the jury of the oracle at Delphi, where the god declared that no one was wiser than he."),
            ),
        ),
        StoryScene(
            id="defense",
            title="The Wisdom of Not Knowing",
            backdrop="trial_defense",
            reference="Apology 21d-30c",
            actors=(
                A("narr", "Narrator", "narrator", 0.04, style=NAVY_DIM, label=False),
                A("socrates", "Socrates", "socrates", 0.26, style=NAVY_GOLD, gesture="teach"),
                A("jury", "Jury", "citizen", 0.52, style=NAVY_DIM),
                A("glaucon", "Friend", "citizen", 0.76, style=NAVY_CYAN),
            ),
            lines=(
                Q("socrates", "I am wiser than this man: neither of us knows anything that is really worth knowing, but he thinks that he has a knowledge which he has not, while I, having no knowledge, do not think that I have.", "Apology 21d", APOLOGY, label="SOCRATES", gesture="teach"),
                D("socrates", "I went about proving that the god was right. I questioned the politicians, the poets and the craftsmen, and I found that those who claimed knowledge knew less than they supposed.", label="SOCRATES"),
                D("jury", "Then you made enemies of every man you questioned. Is that the work of a friend to the city?", label="JURY"),
                Q("socrates", "Men of Athens, I honour and love you; but I shall obey God rather than you, and while I have life and strength I shall never cease from the practice and teaching of philosophy.", "Apology 29d", APOLOGY, label="SOCRATES", gesture="raise"),
                D("glaucon", "He does not ask for mercy. He asks the jury to care for their souls more than their property.", label="FRIEND"),
                Q("socrates", "Are you not ashamed of heaping up the greatest amount of money and honour and reputation, and caring so little about wisdom and truth and the greatest improvement of the soul, which you never regard or heed at all?", "Apology 29d-e", APOLOGY, label="SOCRATES", gesture="point"),
                N("Some jurors nod. Others murmur. The court is restless, and the sun has moved past the walls."),
            ),
        ),
        StoryScene(
            id="verdict",
            title="The Vote and the Sentence",
            backdrop="verdict",
            reference="Apology 36a-38b",
            actors=(
                A("narr", "Narrator", "narrator", 0.06, style=NAVY_DIM, label=False),
                A("socrates", "Socrates", "socrates", 0.28, style=NAVY_GOLD),
                A("jury", "Jury", "citizen", 0.54, style=NAVY_DIM),
                A("accuser", "Accuser", "citizen", 0.78, style=NAVY_RED),
            ),
            lines=(
                N("The jurors cast their votes. By a narrow majority Socrates is found guilty. The accusers demand death, and custom allows the condemned man to propose another penalty."),
                D("accuser", "He should die. He has mocked the city and led the young away from its gods.", label="ACCUSER", gesture="point"),
                D("socrates", "What does a man deserve who has spent his life waking the city like a gadfly? Perhaps maintenance in the Prytaneum, at the city's expense.", label="SOCRATES", gesture="raise"),
                D("jury", "He jokes while his life is at stake. The court will not endure this.", label="JURY"),
                Q("socrates", "For I do nothing but go about persuading you all, old and young alike, not to take thought for your persons or your properties, but first and chiefly to care about the greatest improvement of the soul.", "Apology 30a-b", APOLOGY, label="SOCRATES", gesture="teach"),
                Q("socrates", "And now, if I were to say that this is the greatest good of man, and that the unexamined life is not worth living for a man, you would be still more incredulous.", "Apology 38a", APOLOGY, label="SOCRATES", gesture="raise"),
                N("The jury votes again. The sentence is death."),
            ),
        ),
        StoryScene(
            id="prison-cell",
            title="The Last Day",
            backdrop="prison_cell",
            reference="Apology 40a-42a",
            actors=(
                A("narr", "Narrator", "narrator", 0.06, style=NAVY_DIM, label=False),
                A("socrates", "Socrates", "socrates", 0.30, style=NAVY_GOLD),
                A("glaucon", "Friend", "citizen", 0.54, style=NAVY_CYAN),
                A("guard", "Guard", "citizen", 0.78, style=NAVY_DIM),
            ),
            lines=(
                N("Socrates waits in the prison by the light of a small lamp. His friends come to sit with him, and the guard moves quietly along the corridor."),
                D("glaucon", "The ship from Delos will return tonight, Socrates. Could you not escape, as others have done?", label="FRIEND"),
                D("socrates", "No, my friend. Where a man has placed himself in the service of what is right, there he must stay and face the danger without counting death.", label="SOCRATES", gesture="teach"),
                Q("socrates", "Let us reflect in another way, and we shall see that there is great reason to hope that death is a good; for one of two things: either death is a state of nothingness and utter unconsciousness, or, as men say, there is a change and migration of the soul from this world to another.", "Apology 40c-41a (dramatized summary after Jowett)", APOLOGY, label="SOCRATES", gesture="teach"),
                D("glaucon", "Then you are not afraid?", label="FRIEND"),
                Q("socrates", "The hour of departure has arrived, and we go our ways--I to die, and you to live. Which is better God only knows.", "Apology 42a", APOLOGY, label="SOCRATES", gesture="raise"),
            ),
        ),
        StoryScene(
            id="trial-reflection",
            title="The Examined Life",
            backdrop="final_reflection",
            reference="Apology 41e-42a",
            actors=(
                A("narr", "Narrator", "narrator", 0.08, style=NAVY_DIM, label=False),
                A("socrates", "Socrates", "socrates", 0.34, style=NAVY_GOLD),
                A("glaucon", "Friend", "citizen", 0.60, style=NAVY_CYAN),
            ),
            lines=(
                N("The lamp burns down. The friends remain with Socrates until the guard comes for him at sunset."),
                Q("socrates", "I am not angry with those who condemned me, but I have one favour to ask of them: when my sons grow up, punish them if they care for riches more than virtue.", "Apology 41e (dramatized summary after Jowett)", APOLOGY, label="SOCRATES"),
                D("glaucon", "His last request is not for himself. It is that we should keep asking questions.", label="FRIEND"),
                N("Socrates drinks the cup without trembling. His friends weep, and the city closes the door of the prison behind him."),
                D("socrates", "The unexamined life is not worth living. Remember that, and do not fear the truth.", label="SOCRATES", gesture="raise"),
                N("The scene fades to the small lamp. The trial is over; the questions remain."),
            ),
        ),
    ),
)

# ---------------------------------------------------------------------------
# Episode 3 -- Plato's Sophist
# ---------------------------------------------------------------------------

_SOPHIST = StoryEpisode(
    id="platos-sophist",
    title="Plato's Sophist",
    category="PHILOSOPHY",
    summary="An Eleatic Stranger and Theaetetus hunt the sophist through division, images, not-being and the weaving of the forms.",
    era="ATHENS, c. 360 BC",
    source_note=SOPHIST,
    scenes=(
        StoryScene(
            id="stranger-arrives",
            title="The Stranger from Elea",
            backdrop="athens_agora",
            reference="Sophist 216a-217c",
            actors=(
                A("narr", "Narrator", "narrator", 0.05, style=NAVY_DIM, label=False),
                A("socrates", "Socrates", "socrates", 0.26, style=NAVY_GOLD),
                A("theodorus", "Theodorus", "citizen", 0.48, style=NAVY_CYAN),
                A("stranger", "Eleatic Stranger", "sophist", 0.70, style=NAVY_GOLD),
            ),
            lines=(
                N("The day after the conversation on the Theaetetus, Theodorus arrives with a visitor from Elea, a follower of Parmenides. Socrates receives them warmly."),
                Q("theodorus", "Here we are, Socrates, true to our agreement of yesterday; and we bring with us a stranger from Elea, who is a disciple of Parmenides and Zeno, and a true philosopher.", "Sophist 216a", SOPHIST, label="THEODORUS"),
                D("socrates", "You bring a rare guest, Theodorus. Perhaps he can tell us how the Eleatics distinguish the philosopher, the statesman and the sophist.", label="SOCRATES", gesture="raise"),
                D("stranger", "That is no small task, Socrates. The sophist is a difficult creature to catch, and we must first agree what kind of thing we are hunting.", label="STRANGER"),
                D("socrates", "Then let us hand the inquiry to Theaetetus. He is young and will follow the argument without tiring.", label="SOCRATES", gesture="point"),
            ),
        ),
        StoryScene(
            id="division-hunt",
            title="Hunting by Division",
            backdrop="sophist_studio",
            reference="Sophist 218c-221c",
            actors=(
                A("narr", "Narrator", "narrator", 0.05, style=NAVY_DIM, label=False),
                A("stranger", "Eleatic Stranger", "sophist", 0.28, style=NAVY_GOLD, gesture="teach"),
                A("theaetetus", "Theaetetus", "glaucon", 0.52, style=NAVY_CYAN),
                A("socrates", "Socrates", "socrates", 0.76, style=NAVY_DIM),
            ),
            lines=(
                N("The Stranger begins by dividing arts into kinds, cutting broad classes into smaller ones until the name of the sophist appears at the end of a long branch."),
                Q("stranger", "For as yet you and I have nothing in common about him but the name; but as to the thing to which we give the name, we may perhaps each have a conception of it in our own minds; however, we ought always in every instance to come to agreement about the thing itself by argument rather than about the mere name without argument.", "Sophist 218c", SOPHIST, label="STRANGER", gesture="teach"),
                D("theaetetus", "Then we must not ask what the word means to the crowd. We must follow the divisions and see where the hunt leads.", label="THEAETETUS"),
                D("stranger", "Acquisition is one great branch. Part of it is hunting, and part is exchange. The sophist first appears as a hunter of rich young men, and then as a merchant of learning.", label="STRANGER", gesture="point"),
                D("socrates", "So the same name keeps appearing in different branches. The sophist is many things, and not one simple thing.", label="SOCRATES"),
                N("The Stranger marks each division in the sand. The first definitions are useful, but each one leaves something out."),
            ),
        ),
        StoryScene(
            id="images-and-imitation",
            title="The Juggler and the Image",
            backdrop="sophist_studio",
            reference="Sophist 233d-235b",
            actors=(
                A("narr", "Narrator", "narrator", 0.05, style=NAVY_DIM, label=False),
                A("stranger", "Eleatic Stranger", "sophist", 0.28, style=NAVY_GOLD, gesture="teach"),
                A("theaetetus", "Theaetetus", "glaucon", 0.54, style=NAVY_CYAN),
            ),
            lines=(
                N("A new image appears: the painter. He can make pictures of everything and persuade children that he has made the things themselves. The Stranger asks whether the sophist is such a maker of images in words."),
                D("stranger", "The sophist claims to know all things and to teach virtue to anyone. But can anyone truly possess knowledge of everything?", label="STRANGER", gesture="teach"),
                D("theaetetus", "No. That would be more than human. Yet his hearers believe him.", label="THEAETETUS"),
                D("stranger", "Then he does not possess the knowledge he seems to have. He is an imitator, and his words are images of knowledge rather than knowledge itself.", label="STRANGER", gesture="point"),
                Q("stranger", "That is to say, he must be classed as a juggler and imitator.", "Sophist 235a", SOPHIST, label="STRANGER"),
                N("The Stranger divides image-making again: some images copy the original faithfully, while others are deceptive appearances made to look fair to the eye of the beholder."),
            ),
        ),
        StoryScene(
            id="not-being",
            title="The Problem of Not-Being",
            backdrop="sophist_studio",
            reference="Sophist 236e-258c",
            actors=(
                A("narr", "Narrator", "narrator", 0.04, style=NAVY_DIM, label=False),
                A("stranger", "Eleatic Stranger", "sophist", 0.26, style=NAVY_GOLD, gesture="teach"),
                A("theaetetus", "Theaetetus", "glaucon", 0.50, style=NAVY_CYAN),
                A("socrates", "Socrates", "socrates", 0.74, style=NAVY_DIM),
            ),
            lines=(
                N("If the sophist deals in images, his words are somehow false. But falsehood seems to say what is not, and Parmenides forbade us even to speak of not-being."),
                Q("stranger", "He who says that falsehood exists has the audacity to assert the being of not-being; for this is implied in the possibility of falsehood.", "Sophist 237a", SOPHIST, label="STRANGER", gesture="raise"),
                D("theaetetus", "Then we are caught. If we cannot speak of not-being, how can we say that the sophist speaks falsely?", label="THEAETETUS"),
                D("stranger", "We must question Parmenides himself, gently, as children. We must show that not-being is not simply the opposite of being, but difference.", label="STRANGER", gesture="teach"),
                Q("stranger", "When we speak of not-being, we speak, I suppose, not of something opposed to being, but only different.", "Sophist 257b", SOPHIST, label="STRANGER", gesture="teach"),
                Q("stranger", "For as we said, the nature of the other enters into every one of the forms, and makes it not to be when it is compared with another.", "Sophist 257c (dramatized summary after Jowett)", SOPHIST, label="STRANGER"),
            ),
        ),
        StoryScene(
            id="weaving-the-forms",
            title="The Weaving of the Forms",
            backdrop="sophist_studio",
            reference="Sophist 254d-259d",
            actors=(
                A("narr", "Narrator", "narrator", 0.04, style=NAVY_DIM, label=False),
                A("stranger", "Eleatic Stranger", "sophist", 0.28, style=NAVY_GOLD, gesture="teach"),
                A("theaetetus", "Theaetetus", "glaucon", 0.54, style=NAVY_CYAN),
            ),
            lines=(
                N("The inquiry widens. The Stranger names five great kinds: being, rest, motion, sameness and difference. Some can mix with one another, and some cannot."),
                D("stranger", "Motion is not rest, and rest is not motion. Yet both are, because they share in being. Being itself rests and moves only in a manner of speaking, for it is different from both.", label="STRANGER", gesture="teach"),
                D("theaetetus", "So the forms are not isolated from one another. Some combine, and the art of the philosopher is to know which combinations are possible.", label="THEAETETUS"),
                D("stranger", "And the sophist's art turns out to be a kind of imitation that belongs to the appearance-making part of image-making, in words rather than in paint.", label="STRANGER", gesture="point"),
                N("The net closes around the sophist. He is not a knower, but a maker of appearances who hides in the many-coloured folds of language."),
                D("stranger", "Let us say that the sophist is an imitator of the wise, a juggler who makes falsehoods seem true and who does not know what he pretends to know.", label="STRANGER"),
            ),
        ),
        StoryScene(
            id="sophist-reflection",
            title="The Difficult Middle",
            backdrop="final_reflection",
            reference="Sophist 268d (after Jowett)",
            actors=(
                A("narr", "Narrator", "narrator", 0.08, style=NAVY_DIM, label=False),
                A("stranger", "Eleatic Stranger", "sophist", 0.32, style=NAVY_GOLD),
                A("theaetetus", "Theaetetus", "glaucon", 0.56, style=NAVY_CYAN),
                A("socrates", "Socrates", "socrates", 0.78, style=NAVY_DIM),
            ),
            lines=(
                D("theaetetus", "We have not found one simple definition, Stranger. We have found many branches, and each seems true of part of him.", label="THEAETETUS"),
                D("stranger", "That is the nature of the sophist. He belongs to a many-coloured art, and the hunt must end in a woven definition, not a single thread.", label="STRANGER", gesture="teach"),
                D("socrates", "And what is the lesson for us?", label="SOCRATES"),
                D("stranger", "That speaking truly is not easy when we do not know, and that the appearance of wisdom can be separated from wisdom itself by patient division.", label="STRANGER", gesture="raise"),
                N("Theodorus, the Stranger and Theaetetus leave the colonnade as the light fails. The question of the sophist has become a question about language itself."),
            ),
        ),
    ),
)

# ---------------------------------------------------------------------------
# Episode 4 -- Augustine's City of God
# ---------------------------------------------------------------------------

_CITY = StoryEpisode(
    id="augustines-city-of-god",
    title="Augustine's City of God",
    category="THEOLOGY",
    summary="After Rome falls, Augustine of Hippo answers a pagan charge and describes two cities formed by two loves, intermingled until the end.",
    era="HIPPO, 413-426 AD",
    source_note=CITY,
    scenes=(
        StoryScene(
            id="rome-falls",
            title="The City That Fell",
            backdrop="rome_burning",
            reference="City of God, Book I, Preface",
            actors=(
                A("narr", "Narrator", "narrator", 0.05, style=NAVY_DIM, label=False),
                A("augustine", "Augustine", "augustine", 0.28, style=NAVY_GOLD, gesture="teach"),
                A("citizen", "Roman Citizen", "roman", 0.52, style=NAVY_RED),
                A("friend", "Friend", "citizen", 0.76, style=NAVY_CYAN),
            ),
            lines=(
                N("In 410 the city of Rome is sacked by Alaric and his army. Across the empire, pagans say the old gods have punished Rome because the Christians turned the people away from them."),
                D("citizen", "While we honoured the gods, Rome stood. Now the Christians worship one God, and the barbarians burn our temples and our homes.", label="ROMAN CITIZEN", gesture="point"),
                D("friend", "Augustine, you must answer them. The city that called itself eternal has fallen, and people are asking why.", label="FRIEND"),
                Q("augustine", "The glorious city of God is my theme in this work, which you, my dearest son Marcellinus, suggested, and which is due to you by my promise.", "City of God, Book I, Preface", CITY, translation=DODS, label="AUGUSTINE", gesture="raise"),
                D("augustine", "I will answer those who blame the Christian name for the calamities of Rome. The city of God is not the city of Rome.", label="AUGUSTINE", gesture="teach"),
                N("The smoke rises over the seven hills. Augustine begins a work that will take him thirteen years to finish."),
            ),
        ),
        StoryScene(
            id="two-cities",
            title="Two Cities, Two Loves",
            backdrop="two_cities",
            reference="City of God, Book XIV, ch. 1, 28",
            actors=(
                A("narr", "Narrator", "narrator", 0.05, style=NAVY_DIM, label=False),
                A("augustine", "Augustine", "augustine", 0.28, style=NAVY_GOLD, gesture="teach"),
                A("friend", "Friend", "citizen", 0.52, style=NAVY_CYAN),
                A("citizen", "Roman Citizen", "roman", 0.76, style=NAVY_RED),
            ),
            lines=(
                Q("augustine", "And thus it has come to pass, that though there are very many and great nations all over the earth, whose rites and customs, speech, arms, and dress, are distinguished by marked differences, yet there are no more than two kinds of human society, which we may justly call two cities, according to the language of our Scriptures.", "City of God, Book XIV, ch. 1", CITY, translation=DODS, label="AUGUSTINE", gesture="teach"),
                D("friend", "Only two? Then all the empires of the world belong to one of them?", label="FRIEND"),
                Q("augustine", "Accordingly, two cities have been formed by two loves: the earthly by the love of self, even to the contempt of God; the heavenly by the love of God, even to the contempt of self.", "City of God, Book XIV, ch. 28", CITY, translation=DODS, label="AUGUSTINE", gesture="raise"),
                Q("augustine", "The former, in a word, glories in itself, the latter in the Lord.", "City of God, Book XIV, ch. 28", CITY, translation=DODS, label="AUGUSTINE"),
                D("citizen", "But the two cities live together in the same streets. We buy and sell in the same market and serve in the same army.", label="ROMAN CITIZEN"),
                D("augustine", "They are indeed intermingled in this age. Only at the last judgment will they be separated.", label="AUGUSTINE", gesture="teach"),
            ),
        ),
        StoryScene(
            id="augustine-study",
            title="The Writer at Hippo",
            backdrop="augustine_study",
            reference="City of God, Book XIX, ch. 19, 21",
            actors=(
                A("narr", "Narrator", "narrator", 0.05, style=NAVY_DIM, label=False),
                A("augustine", "Augustine", "augustine", 0.30, style=NAVY_GOLD, gesture="teach"),
                A("friend", "Friend", "citizen", 0.56, style=NAVY_CYAN),
            ),
            lines=(
                N("In his study at Hippo, Augustine writes by lamplight. Around him are the memories of his own restless youth and the long road that led him to the Christian faith."),
                D("friend", "You write of the earthly city as if you knew it from the inside, Augustine.", label="FRIEND"),
                D("augustine", "I do. I loved glory, pleasure and the praise of men. Grace found me when I was running from it.", label="AUGUSTINE", gesture="pray"),
                D("augustine", "Peace is the great desire of every city. Even war is waged for the sake of peace. But the earthly city cannot give a peace that lasts.", label="AUGUSTINE", gesture="teach"),
                D("friend", "Then what should we seek while we live among the earthly?"),
                D("augustine", "To use the goods of this world without being mastered by them, and to love the city above all.", label="AUGUSTINE", gesture="raise"),
                N("The candle flickers. Augustine takes a fresh sheet and begins to write about the two ends of love."),
            ),
        ),
        StoryScene(
            id="rome-street",
            title="The Intermingled City",
            backdrop="rome_street",
            reference="City of God, Book I, ch. 35; Book XIV, ch. 28",
            actors=(
                A("narr", "Narrator", "narrator", 0.05, style=NAVY_DIM, label=False),
                A("augustine", "Augustine", "augustine", 0.28, style=NAVY_GOLD),
                A("citizen", "Roman Citizen", "roman", 0.50, style=NAVY_RED),
                A("friend", "Friend", "citizen", 0.74, style=NAVY_CYAN),
            ),
            lines=(
                N("In the streets of a Roman city, citizens of both kinds pass each other daily: the proud and the humble, the violent and the merciful, the grasping and the generous."),
                D("citizen", "If your city is not Rome, then what is it? Where can it be seen?", label="ROMAN CITIZEN", gesture="point"),
                D("augustine", "It is seen where a man loves God above himself and his neighbour as himself. Its citizens are scattered through every nation, yet they belong to one city.", label="AUGUSTINE", gesture="teach"),
                D("friend", "And the earthly city?", label="FRIEND"),
                D("augustine", "It glories in its own power and seeks glory from men. It may do great deeds, but it cannot overcome the love of self.", label="AUGUSTINE"),
                D("citizen", "Then the fall of Rome is not the end of the world.", label="ROMAN CITIZEN"),
                D("augustine", "No. Cities rise and fall; the city of God remains. The sack of Rome is a warning, not a final judgment.", label="AUGUSTINE", gesture="raise"),
            ),
        ),
        StoryScene(
            id="pilgrimage",
            title="On Pilgrimage in Time",
            backdrop="pilgrim_road",
            reference="City of God, Book XV, ch. 1; Book XIX, ch. 17",
            actors=(
                A("narr", "Narrator", "narrator", 0.05, style=NAVY_DIM, label=False),
                A("augustine", "Augustine", "augustine", 0.28, style=NAVY_GOLD, gesture="teach"),
                A("friend", "Friend", "citizen", 0.54, style=NAVY_CYAN),
            ),
            lines=(
                N("Augustine calls the people of God a pilgrim city. It does not rule the earth as Rome did; it walks through time as a stranger, looking for a homeland it has not yet seen."),
                D("friend", "So we are not called to flee the world, but to live in it differently?"),
                D("augustine", "Yes. The pilgrim uses the peace of Babylon for the sake of the peace of Jerusalem, but does not put his hope in Babylon.", label="AUGUSTINE", gesture="teach"),
                D("augustine", "The earthly city loves its own power; the pilgrim city loves the God who made both cities. That love changes how we bear suffering and how we use power.", label="AUGUSTINE", gesture="raise"),
                N("The road climbs a low hill. Far off, a city with towers is visible, and the pilgrim does not mistake it for the destination."),
                D("friend", "Then we walk, and we wait, and we do not lose heart."),
            ),
        ),
        StoryScene(
            id="city-of-god-reflection",
            title="The End Without End",
            backdrop="celestial_city",
            reference="City of God, Book XXII, ch. 30",
            actors=(
                A("narr", "Narrator", "narrator", 0.05, style=NAVY_DIM, label=False),
                A("augustine", "Augustine", "augustine", 0.32, style=NAVY_GOLD, gesture="raise"),
                A("friend", "Friend", "citizen", 0.58, style=NAVY_CYAN),
            ),
            lines=(
                N("The last book looks beyond history to the peace of the heavenly city, where all the longings of the human heart are answered."),
                Q("augustine", "There we shall rest and see, we shall see and love, we shall love and praise. Behold what will be at the end without end. For what other end do we have, if not to reach the kingdom which has no end?", "City of God, Book XXII, ch. 30", CITY, translation=DODS, label="AUGUSTINE", gesture="raise"),
                D("friend", "Then the two cities are not two places on a map, but two ways of loving.", label="FRIEND"),
                D("augustine", "Yes. And every soul must choose which city it belongs to, even while both are woven together in this present age.", label="AUGUSTINE", gesture="teach"),
                N("The vision ends in light: a city without a temple, because the Lord himself is its temple, and a peace that cannot be taken away."),
            ),
        ),
    ),
)

# ---------------------------------------------------------------------------
# Episode 5 -- The Pilgrim's Progress
# ---------------------------------------------------------------------------

_PILGRIM = StoryEpisode(
    id="pilgrims-progress",
    title="The Pilgrim's Progress",
    category="ALLEGORY",
    summary="Christian flees the City of Destruction with a burden on his back, passes the Slough of Despond, the Wicket-gate, the Cross and Vanity Fair, and crosses the river to the Celestial City.",
    era="ENGLAND, 1678",
    source_note=PILGRIM,
    scenes=(
        StoryScene(
            id="city-of-destruction",
            title="The Burden and the Book",
            backdrop="rome_street",
            reference="Part I: The First Stage",
            actors=(
                A("narr", "Narrator", "narrator", 0.05, style=NAVY_DIM, label=False),
                A("christian", "Christian", "pilgrim", 0.28, style=NAVY_CYAN, gesture="hold"),
                A("evangelist", "Evangelist", "evangelist", 0.54, style=NAVY_GOLD, gesture="point"),
                A("citizen", "Neighbour", "citizen", 0.78, style=NAVY_DIM),
            ),
            lines=(
                N("A dreamer sees a man in rags standing in a city, a book in his hand and a heavy burden on his back. As he reads, he trembles and cries out."),
                Q("christian", "As I walked through the wilderness of this world, I lighted on a certain place where was a den; and I laid me down in that place to sleep: and, as I slept, I dreamed a dream. I dreamed, and behold, I saw a man clothed with rags, standing in a certain place, with his face from his own house, a book in his hand, and a great burden upon his back.", "The Author's Apology / Opening", PILGRIM, translation=BUNYAN, label="DREAMER", gesture="point"),
                D("christian", "What shall I do? The city I live in will be burned with fire from heaven, and I do not know how to escape.", label="CHRISTIAN", gesture="raise"),
                D("citizen", "Stay with us, neighbour. You are troubled by too much reading. Enjoy the town and forget these fears.", label="NEIGHBOUR"),
                D("evangelist", "Do you see that small light in the distance? Keep it in your eye and go straight toward it. You will find a gate, and there you will be told what to do.", label="EVANGELIST", gesture="point"),
            ),
        ),
        StoryScene(
            id="slough-of-despond",
            title="The Slough of Despond",
            backdrop="slough_despair",
            reference="Part I: The Slough of Despond",
            actors=(
                A("narr", "Narrator", "narrator", 0.05, style=NAVY_DIM, label=False),
                A("christian", "Christian", "pilgrim", 0.28, style=NAVY_CYAN, gesture="raise"),
                A("pliable", "Pliable", "citizen", 0.50, style=NAVY_GOLD),
                A("help", "Help", "citizen", 0.74, style=NAVY_CYAN, gesture="hold"),
            ),
            lines=(
                N("Christian and his neighbour Pliable hurry across the plain. Talking of the journey, they fail to watch the ground, and both fall suddenly into a miry bog."),
                Q("narr", "Now, I saw in my dream, that just as they had ended this talk, they drew nigh to a very miry slough or swamp, that was in the midst of the plain; and they, being heedless, did both fall suddenly into the bog. The name of the slough was Despond.", "Part I: The Slough of Despond", PILGRIM, translation=BUNYAN, label="DREAMER"),
                D("pliable", "Neighbour Christian, where are you now? I did not expect such danger on the first day.", label="PLIABLE", gesture="raise"),
                D("christian", "I am sinking under the weight of my burden. Give me your hand, Pliable, and help me toward the other side!", label="CHRISTIAN", gesture="raise"),
                D("pliable", "This is too hard for me. I am going back to my own house. If you get out alive, you may keep the brave country to yourself.", label="PLIABLE"),
                D("help", "Take heart, Christian. This bog is made of the fears and doubts that rise in the soul. Give me your hand, and step firmly toward the far bank.", label="HELP", gesture="hold"),
            ),
        ),
        StoryScene(
            id="wicket-gate",
            title="The Wicket-Gate",
            backdrop="wicket_gate",
            reference="Part I: The Wicket-gate",
            actors=(
                A("narr", "Narrator", "narrator", 0.05, style=NAVY_DIM, label=False),
                A("christian", "Christian", "pilgrim", 0.30, style=NAVY_CYAN, gesture="hold"),
                A("goodwill", "Goodwill", "watchman", 0.56, style=NAVY_GOLD, gesture="raise"),
            ),
            lines=(
                N("Christian reaches a narrow gate set in a wall. Above it a small lantern burns, and the gatekeeper opens to his knock."),
                D("goodwill", "Who is there, and where have you come from?", label="GOODWILL", gesture="raise"),
                D("christian", "I am a heavy-laden sinner from the City of Destruction. I was told that in this place I would be shown how to be rid of my burden.", label="CHRISTIAN"),
                D("goodwill", "A man may not enter here unless he is willing to leave something behind. Your burden cannot come through this gate with you.", label="GOODWILL"),
                Q("evangelist", "Keep that light in your eye, and go up directly thereto: so shalt thou see the gate; at which, when thou knockest, it shall be told thee what thou shalt do.", "Part I: Evangelist and the Light", PILGRIM, translation=BUNYAN, label="EVANGELIST"),
                D("christian", "Then I will knock and wait. I have nowhere else to go.", label="CHRISTIAN", gesture="raise"),
                N("The gate opens. Beyond it the road climbs toward a hill, and the morning light is stronger than it was in the city."),
            ),
        ),
        StoryScene(
            id="cross-hill",
            title="The Cross and the Sepulchre",
            backdrop="cross_hill",
            reference="Part I: The Cross",
            actors=(
                A("narr", "Narrator", "narrator", 0.04, style=NAVY_DIM, label=False),
                A("christian", "Christian", "pilgrim", 0.28, style=NAVY_CYAN, elevation=0.10, gesture="raise"),
                A("shining1", "Shining One", "angel", 0.54, style=NAVY_GOLD, elevation=0.12),
                A("shining2", "Shining One", "angel", 0.74, style=NAVY_GOLD, elevation=0.12),
            ),
            lines=(
                N("The road comes to a place somewhat ascending. On the hill stands a cross, and a little below it a sepulchre cut in the rock."),
                Q("narr", "So I saw in my dream, that just as Christian came up with the cross, his burden loosed from off his shoulders, and fell from off his back, and began to tumble, and so continued to do, till it came to the mouth of the sepulchre, where it fell in, and I saw it no more.", "Part I: The Cross", PILGRIM, translation=BUNYAN, label="DREAMER"),
                D("christian", "He hath given me rest by his sorrow, and life by his death. I stood still to look and wonder, and the sight of the cross eased me of my burden.", label="CHRISTIAN", gesture="raise"),
                D("shining1", "Peace be to you. Your sins are forgiven.", label="SHINING ONE", gesture="raise"),
                D("shining2", "Rise, and go on your way. You have a roll to carry, and a city to reach. Look on it as you run, and give it in at the gate.", label="SHINING ONE", gesture="point"),
                N("Christian gives three leaps of joy and goes on singing. The burden has fallen into the sepulchre, and he will see it no more."),
            ),
        ),
        StoryScene(
            id="vanity-fair",
            title="Vanity Fair",
            backdrop="vanity_fair",
            reference="Part I: Vanity Fair",
            actors=(
                A("narr", "Narrator", "narrator", 0.04, style=NAVY_DIM, label=False),
                A("christian", "Christian", "pilgrim", 0.24, style=NAVY_CYAN),
                A("faithful", "Faithful", "pilgrim", 0.40, style=NAVY_GOLD),
                A("vendor", "Fair Vendor", "citizen", 0.62, style=NAVY_RED, gesture="point"),
                A("crowd", "Crowd", "citizen", 0.80, style=NAVY_DIM),
            ),
            lines=(
                N("Christian and Faithful come to a town called Vanity, where a fair is kept all the year long. Every kind of merchandise is sold there, and every pleasure is on display."),
                Q("narr", "It beareth the name of Vanity Fair because the town where it is kept is lighter than vanity; and, also because all that is there sold, or that cometh thither, is vanity.", "Part I: Vanity Fair", PILGRIM, translation=BUNYAN, label="DREAMER"),
                D("vendor", "Buy, buy! Houses, lands, honours, pleasures, titles and kingdoms! What will you give for a little glory?", label="FAIR VENDOR", gesture="point"),
                D("christian", "We buy the truth. We will not trade the way to the Celestial City for anything sold in this fair.", label="CHRISTIAN", gesture="raise"),
                D("faithful", "The market is loud, and the crowd hates to be told that its treasures are vanity. But we must speak the truth while we are here.", label="FAITHFUL"),
                D("vendor", "They despise our goods and disturb the fair! Take them before the judges!", label="FAIR VENDOR", gesture="raise"),
                N("The crowd surges around them. Faithful is condemned and taken away, but a chariot waits for him, and Christian escapes the fair with his life."),
            ),
        ),
        StoryScene(
            id="river-crossing",
            title="The River of Death",
            backdrop="river_crossing",
            reference="Part I: The River of Death",
            actors=(
                A("narr", "Narrator", "narrator", 0.05, style=NAVY_DIM, label=False),
                A("christian", "Christian", "pilgrim", 0.28, style=NAVY_CYAN, gesture="pray"),
                A("hopeful", "Hopeful", "pilgrim", 0.50, style=NAVY_GOLD, gesture="hold"),
            ),
            lines=(
                N("At last the pilgrims reach a wide river with no bridge. On the far bank lies the gate of the Celestial City, and the water is deep and cold."),
                D("christian", "Hopeful, the river is deeper than I feared. My old doubts are coming back to me, and I begin to sink.", label="CHRISTIAN", gesture="raise"),
                D("hopeful", "Brother, I see the gate across the water. Take my hand and do not look down. The Lord of the city is faithful.", label="HOPEFUL", gesture="hold"),
                D("christian", "I am sinking in my own fear, but I feel the bottom, and it is sound. I will go on.", label="CHRISTIAN", gesture="pray"),
                D("hopeful", "The water shall not drown you. Keep your face toward the gate and trust the one who called you.", label="HOPEFUL", gesture="raise"),
                N("The two pilgrims struggle through the river and come up on the far bank. Two shining ones meet them there, and the gate of the city stands open."),
            ),
        ),
        StoryScene(
            id="celestial-city",
            title="The Celestial City",
            backdrop="celestial_city",
            reference="Part I: The Celestial City",
            actors=(
                A("narr", "Narrator", "narrator", 0.05, style=NAVY_DIM, label=False),
                A("christian", "Christian", "pilgrim", 0.30, style=NAVY_CYAN, elevation=0.14, gesture="raise"),
                A("hopeful", "Hopeful", "pilgrim", 0.48, style=NAVY_GOLD, elevation=0.14, gesture="raise"),
                A("angel", "Shining One", "angel", 0.68, style=NAVY_GOLD, elevation=0.16),
            ),
            lines=(
                N("They go up the hill toward the city. The walls shine like gold, and the gate is open to receive them."),
                Q("narr", "Now I saw in my dream, that these two men went in at the gate; and lo, as they entered, they were transfigured; and they had raiment put on that shone like gold.", "Part I: The Celestial City", PILGRIM, translation=BUNYAN, label="DREAMER"),
                D("angel", "Enter, you blessed of the Lord. Your pilgrimage is finished, and your rest has begun.", label="SHINING ONE", gesture="raise"),
                D("christian", "I have come through the slough and the river, and the burden is gone. I see the King in his beauty.", label="CHRISTIAN", gesture="raise"),
                D("hopeful", "We shall rest and see, and we shall not remember the labour of the road any more.", label="HOPEFUL", gesture="raise"),
                N("The gate closes behind them. The dreamer wakes, and the road from the City of Destruction still lies open for every pilgrim who will take it."),
            ),
        ),
    ),
)

EPISODES: Tuple[StoryEpisode, ...] = (_CAVE, _TRIAL, _SOPHIST, _CITY, _PILGRIM)


class ClassicsChannel(story.StoryChannel):
    id = "classics"
    number = 26
    name = "The Classics"
    tagline = "Animated graphic-novel philosophy and allegory with verified public-domain quotations."
    channel_key = "classics"
    channel_title = "The Classics"
    episodes = EPISODES
    source_badge = "CLASSICS"
    source_note = "Public-domain translations: Plato (Jowett), Augustine (Dods), Bunyan (1678)"
    preview_episode = 0


def create(width: int, height: int, ascii_only: bool = False, rng=None,
           ui_visible: bool = True) -> ClassicsChannel:
    return ClassicsChannel(width, height, ascii_only=ascii_only, rng=rng,
                           ui_visible=ui_visible)
