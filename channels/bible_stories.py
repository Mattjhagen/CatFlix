"""MattFlix V2.4 CH 25 -- Bible Stories TV.

Deep animated graphic-novel read-along episodes drawn with the shared
storytelling engine. Scripture quotations use the King James Version
(public domain, 1769 text) and are labelled with book, chapter and verse.
Dramatized links and character business are original narration and are
always marked as such; they are not quotations.
"""

from __future__ import annotations

from typing import List, Tuple

import story
from engine import NAVY, NAVY_CYAN, NAVY_DIM, NAVY_GOLD, NAVY_RED
from story import Actor, DialogueLine, StoryEpisode, StoryScene

KJV = "KJV"
SOURCE = "The Holy Bible, King James Version (public domain)"


def A(cid: str, name: str, role: str, x: float, *, style: int = NAVY_CYAN,
      elevation: float = 0.0, facing: int = 1, x_to: float = -1.0,
      motion: str = "", label: bool = True, **extra) -> Actor:
    return Actor(cid, name, role, x, style, elevation=elevation, facing=facing,
                 x_to=x_to, motion=motion, label=label)


def S(speaker: str, text: str, reference: str, *, label: str = "",
      gesture: str = "", translation: str = KJV) -> DialogueLine:
    """A verified public-domain scripture quotation."""
    return DialogueLine(speaker, text, kind="scripture", reference=reference,
                        source=KJV, speaker_label=label, gesture=gesture,
                        translation=translation)


def N(text: str, reference: str = "") -> DialogueLine:
    """Original dramatized narration -- never presented as a quotation."""
    return DialogueLine("narrator", text, kind="narration", reference=reference)


def D(speaker: str, text: str, *, label: str = "", gesture: str = "") -> DialogueLine:
    """Original dramatized dialogue."""
    return DialogueLine(speaker, text, kind="dialogue", speaker_label=label,
                        gesture=gesture)


# ---------------------------------------------------------------------------
# Episode 1 -- The Birth of Jesus
# ---------------------------------------------------------------------------

_BIRTH = StoryEpisode(
    id="birth-of-jesus",
    title="The Birth of Jesus",
    category="GOSPEL",
    summary="Shepherds, a manger and a star: the nativity in eight animated scenes from Luke 2 and Matthew 2.",
    era="ROMAN JUDEA",
    source_note=SOURCE,
    scenes=(
        StoryScene(
            id="road-to-bethlehem",
            title="The Road to Bethlehem",
            backdrop="road_bethlehem",
            reference="Luke 2:1-5",
            actors=(
                A("narr", "Narrator", "narrator", 0.12, style=NAVY_DIM, label=False),
                A("mary", "Mary", "mary", 0.34, style=NAVY_CYAN, x_to=0.42, motion="walk"),
                A("joseph", "Joseph", "joseph", 0.52, style=NAVY_GOLD, x_to=0.60, motion="walk"),
                A("donkey", "Donkey", "donkey", 0.74, style=NAVY_DIM, x_to=0.82, motion="walk"),
            ),
            lines=(
                N("The hill road runs south from Nazareth. Mary and Joseph travel toward Bethlehem because Caesar Augustus has ordered a census of the whole empire."),
                S("narr", "And it came to pass in those days, that there went out a decree from Caesar Augustus, that all the world should be taxed.", "Luke 2:1", label="EVANGELIST"),
                S("narr", "(And this taxing was first made when Cyrenius was governor of Syria.) And all went to be taxed, every one into his own city.", "Luke 2:2-3", label="EVANGELIST"),
                S("narr", "And Joseph also went up from Galilee, out of the city of Nazareth, into Judaea, unto the city of David, which is called Bethlehem; (because he was of the house and lineage of David:) To be taxed with Mary his espoused wife, being great with child.", "Luke 2:4-5", label="EVANGELIST"),
                D("joseph", "We are nearly there, Mary. Bethlehem is over the next ridge, and the old shepherd tracks will lead us to the gate.", label="JOSEPH", gesture="point"),
                D("mary", "Then let us keep to the road while there is light. The Lord has brought us this far from Galilee.", label="MARY", gesture="raise"),
            ),
        ),
        StoryScene(
            id="bethlehem-night",
            title="No Room in the Inn",
            backdrop="bethlehem_night",
            reference="Luke 2:6-7",
            actors=(
                A("narr", "Narrator", "narrator", 0.12, style=NAVY_DIM, label=False),
                A("joseph", "Joseph", "joseph", 0.34, style=NAVY_GOLD),
                A("mary", "Mary", "mary", 0.55, style=NAVY_CYAN),
                A("innkeeper", "Innkeeper", "citizen", 0.78, style=NAVY_DIM),
            ),
            lines=(
                N("Bethlehem is crowded with families who have come for the taxing. Every doorway glows with firelight, and every lodging is already full."),
                D("joseph", "Good sir, we have no more strength for the road. Is there any corner left for my wife to rest?", label="JOSEPH", gesture="raise"),
                D("innkeeper", "The guest room is filled, and my own family sleeps by the hearth. I have nothing to offer but the stable behind the house, where the beasts are kept warm.", label="INNKEEPER"),
                D("mary", "Then the stable will do. A roof and clean straw are enough for us tonight.", label="MARY", gesture="raise"),
                S("narr", "And so it was, that, while they were there, the days were accomplished that she should be delivered.", "Luke 2:6", label="EVANGELIST"),
                S("narr", "And she brought forth her firstborn son, and wrapped him in swaddling clothes, and laid him in a manger; because there was no room for them in the inn.", "Luke 2:7", label="EVANGELIST"),
            ),
        ),
        StoryScene(
            id="the-stable",
            title="The Stable and the Manger",
            backdrop="stable",
            reference="Luke 2:7, 12",
            actors=(
                A("narr", "Narrator", "narrator", 0.08, style=NAVY_DIM, label=False),
                A("mary", "Mary", "mary", 0.28, style=NAVY_CYAN),
                A("joseph", "Joseph", "joseph", 0.46, style=NAVY_GOLD),
                A("baby", "Jesus", "baby", 0.36, style=NAVY, elevation=0.16, facing=1),
                A("sheep", "Sheep", "sheep", 0.66, style=NAVY_DIM),
            ),
            lines=(
                N("Inside the stable the animals shift and settle. Joseph clears a bed of straw and Mary lays the child in the feeding trough, wrapped against the cold."),
                S("narr", "And this shall be a sign unto you; Ye shall find the babe wrapped in swaddling clothes, lying in a manger.", "Luke 2:12", label="EVANGELIST"),
                D("mary", "Joseph, look how quietly he rests. Heaven has given us a son in a borrowed room.", label="MARY", gesture="hold"),
                D("joseph", "I will keep watch by the door and feed the fire. No harm will come near this place tonight.", label="JOSEPH"),
                N("The lamp burns low. The cattle breathe in the dark, and the child sleeps in the manger as the angelic announcement goes out across the fields."),
            ),
        ),
        StoryScene(
            id="shepherds-field",
            title="Shepherds in the Field",
            backdrop="shepherds_field",
            reference="Luke 2:8-9",
            actors=(
                A("narr", "Narrator", "narrator", 0.08, style=NAVY_DIM, label=False),
                A("shepherd1", "Shepherd", "shepherd", 0.28, style=NAVY_GOLD),
                A("shepherd2", "Shepherd", "shepherd", 0.48, style=NAVY_CYAN),
                A("sheep", "Sheep", "sheep", 0.68, style=NAVY_DIM),
            ),
            lines=(
                N("Outside Bethlehem, shepherds keep the night watch. The sheep have bedded down in the grass, and the sky is full of stars."),
                S("narr", "And there were in the same country shepherds abiding in the field, keeping watch over their flock by night.", "Luke 2:8", label="EVANGELIST"),
                D("shepherd1", "The flock is quiet tonight. Even the wind has fallen still over the valley.", label="SHEPHERD"),
                S("narr", "And, lo, the angel of the Lord came upon them, and the glory of the Lord shone round about them: and they were sore afraid.", "Luke 2:9", label="EVANGELIST"),
                D("shepherd2", "The light! It is not the dawn. Something is happening above the hills!", label="SHEPHERD", gesture="raise"),
            ),
        ),
        StoryScene(
            id="the-angel",
            title="The Angel and the Heavenly Host",
            backdrop="angel_host",
            reference="Luke 2:10-14",
            actors=(
                A("narr", "Narrator", "narrator", 0.06, style=NAVY_DIM, label=False),
                A("angel", "Angel", "angel", 0.30, style=NAVY_GOLD, elevation=0.18, gesture="raise"),
                A("shepherd1", "Shepherd", "shepherd", 0.52, style=NAVY_CYAN, gesture="kneel"),
                A("shepherd2", "Shepherd", "shepherd", 0.68, style=NAVY_DIM),
                A("sheep", "Sheep", "sheep", 0.84, style=NAVY_DIM),
            ),
            lines=(
                N("The glory of the Lord fills the field. The shepherds shield their eyes as the messenger speaks."),
                S("angel", "And the angel said unto them, Fear not: for, behold, I bring you good tidings of great joy, which shall be to all people.", "Luke 2:10", label="ANGEL", gesture="raise"),
                S("angel", "For unto you is born this day in the city of David a Saviour, which is Christ the Lord.", "Luke 2:11", label="ANGEL", gesture="raise"),
                S("angel", "And this shall be a sign unto you; Ye shall find the babe wrapped in swaddling clothes, lying in a manger.", "Luke 2:12", label="ANGEL"),
                S("narr", "And suddenly there was with the angel a multitude of the heavenly host praising God, and saying,", "Luke 2:13", label="HEAVENLY HOST"),
                S("narr", "Glory to God in the highest, and on earth peace, good will toward men.", "Luke 2:14", label="HEAVENLY HOST"),
            ),
        ),
        StoryScene(
            id="shepherd-visit",
            title="The Shepherds Visit the Child",
            backdrop="stable",
            reference="Luke 2:15-20",
            actors=(
                A("narr", "Narrator", "narrator", 0.06, style=NAVY_DIM, label=False),
                A("mary", "Mary", "mary", 0.26, style=NAVY_CYAN),
                A("joseph", "Joseph", "joseph", 0.44, style=NAVY_GOLD),
                A("baby", "Jesus", "baby", 0.34, style=NAVY, elevation=0.16),
                A("shepherd1", "Shepherd", "shepherd", 0.66, style=NAVY_GOLD, x_to=0.58, motion="walk"),
                A("shepherd2", "Shepherd", "shepherd", 0.82, style=NAVY_DIM),
            ),
            lines=(
                N("The shepherds leave their flocks and hurry into the town. They find the stable just as the angel said, and kneel beside the manger."),
                S("narr", "And it came to pass, as the angels were gone away from them into heaven, the shepherds said one to another, Let us now go even unto Bethlehem, and see this thing which is come to pass, which the Lord hath made known unto us.", "Luke 2:15", label="EVANGELIST"),
                S("narr", "And they came with haste, and found Mary, and Joseph, and the babe lying in a manger.", "Luke 2:16", label="EVANGELIST"),
                D("shepherd1", "We were watching our sheep when the sky blazed with light. The angel told us of a Saviour, and here he lies.", label="SHEPHERD", gesture="hold"),
                S("narr", "And when they had seen it, they made known abroad the saying which was told them concerning this child.", "Luke 2:17", label="EVANGELIST"),
                S("narr", "But Mary kept all these things, and pondered them in her heart.", "Luke 2:19", label="EVANGELIST"),
                S("narr", "And the shepherds returned, glorifying and praising God for all the things that they had heard and seen, as it was told unto them.", "Luke 2:20", label="EVANGELIST"),
            ),
        ),
        StoryScene(
            id="wise-men",
            title="The Wise Men and the Star",
            backdrop="wise_men",
            reference="Matthew 2:1-2, 9-11",
            actors=(
                A("narr", "Narrator", "narrator", 0.05, style=NAVY_DIM, label=False),
                A("wise1", "Wise Man", "wise_man", 0.22, style=NAVY_GOLD),
                A("wise2", "Wise Man", "wise_man", 0.38, style=NAVY_CYAN),
                A("wise3", "Wise Man", "wise_man", 0.54, style=NAVY_RED),
                A("mary", "Mary", "mary", 0.72, style=NAVY_CYAN),
                A("baby", "Jesus", "baby", 0.78, style=NAVY, elevation=0.18),
            ),
            lines=(
                N("Wise men from the east arrive in Jerusalem, carrying gifts and asking after a newborn king. A star has led them across the desert."),
                S("narr", "Now when Jesus was born in Bethlehem of Judaea in the days of Herod the king, behold, there came wise men from the east to Jerusalem,", "Matthew 2:1", label="EVANGELIST"),
                S("narr", "Saying, Where is he that is born King of the Jews? for we have seen his star in the east, and are come to worship him.", "Matthew 2:2", label="EVANGELIST"),
                D("wise1", "We have followed the star from our own country. We bring gold for a king, frankincense for a priest, and myrrh for the suffering he will bear.", label="WISE MAN", gesture="hold"),
                S("narr", "When they had heard the king, they departed; and, lo, the star, which they saw in the east, went before them, till it came and stood over where the young child was.", "Matthew 2:9", label="EVANGELIST"),
                S("narr", "When they saw the star, they rejoiced with exceeding great joy.", "Matthew 2:10", label="EVANGELIST"),
                S("narr", "And when they were come into the house, they saw the young child with Mary his mother, and fell down, and worshipped him: and when they had opened their treasures, they presented unto him gifts; gold, and frankincense and myrrh.", "Matthew 2:11", label="EVANGELIST"),
            ),
        ),
        StoryScene(
            id="birth-reflection",
            title="The Light in the Darkness",
            backdrop="reflection",
            reference="Luke 2:19, 30-32",
            actors=(
                A("narr", "Narrator", "narrator", 0.16, style=NAVY_DIM, label=False),
                A("mary", "Mary", "mary", 0.44, style=NAVY_CYAN),
                A("baby", "Jesus", "baby", 0.52, style=NAVY, elevation=0.15),
            ),
            lines=(
                N("The shepherds have gone back to their fields, and the wise men will return by another road. The stable is quiet again except for the breathing of the animals."),
                S("narr", "For mine eyes have seen thy salvation, Which thou hast prepared before the face of all people; A light to lighten the Gentiles, and the glory of thy people Israel.", "Luke 2:30-32", label="SIMEON"),
                N("Mary remembers every word spoken over the child and holds them close. The one who has come into the world enters it in weakness, in a borrowed room, in the cold of the night."),
                D("mary", "Let every generation call this night the night of mercy. The Lord has remembered his promise, and he has not forgotten the poor.", label="MARY", gesture="pray"),
                N("The scene closes on the manger. The story of the child has only just begun."),
            ),
        ),
    ),
)

# ---------------------------------------------------------------------------
# Episode 2 -- David and Goliath
# ---------------------------------------------------------------------------

_DAVID = StoryEpisode(
    id="david-and-goliath",
    title="David and Goliath",
    category="KINGDOM",
    summary="A shepherd boy, five smooth stones and the giant of Gath: the battle in the valley of Elah from 1 Samuel 17.",
    era="ANCIENT ISRAEL",
    source_note=SOURCE,
    scenes=(
        StoryScene(
            id="david-sheep",
            title="The Shepherd and His Flock",
            backdrop="david_sheep",
            reference="1 Samuel 17:34-35",
            actors=(
                A("narr", "Narrator", "narrator", 0.08, style=NAVY_DIM, label=False),
                A("david", "David", "david", 0.30, style=NAVY_CYAN, x_to=0.42, motion="walk"),
                A("sheep", "Sheep", "sheep", 0.62, style=NAVY_DIM),
                A("lion", "Lion", "lion", 0.80, style=NAVY_GOLD, x_to=0.68, motion="walk"),
            ),
            lines=(
                N("David is the youngest son of Jesse, keeping his father's sheep on the hills above Bethlehem. He knows the wild beasts that circle the flock at night."),
                S("david", "Thy servant kept his father's sheep, and there came a lion, and a bear, and took a lamb out of the flock:", "1 Samuel 17:34", label="DAVID"),
                S("david", "And I went out after him, and smote him, and delivered it out of his mouth: and when he arose against me, I caught him by his beard, and smote him, and slew him.", "1 Samuel 17:35", label="DAVID", gesture="raise"),
                D("david", "The Lord who kept me from the lion and the bear will keep me in the day of trouble. I do not carry this staff alone.", label="DAVID", gesture="hold"),
                N("But the valley below is filling with the noise of two armies. David's father sends him with bread and cheese for his brothers, and he goes down toward the camp of Israel."),
            ),
        ),
        StoryScene(
            id="israelite-camp",
            title="Two Armies at the Valley of Elah",
            backdrop="israelite_camp",
            reference="1 Samuel 17:1-4",
            actors=(
                A("narr", "Narrator", "narrator", 0.06, style=NAVY_DIM, label=False),
                A("saul", "Saul", "saul", 0.28, style=NAVY_GOLD),
                A("israelite", "Israelite", "israelite", 0.50, style=NAVY_CYAN),
                A("david", "David", "david", 0.72, style=NAVY_CYAN, x_to=0.64, motion="walk"),
            ),
            lines=(
                N("The Philistines have pitched their tents between Shochoh and Azekah. Across the valley, Saul and the men of Israel wait in battle order."),
                S("narr", "Now the Philistines gathered together their armies to battle, and were gathered together at Shochoh, which belongeth to Judah, and pitched between Shochoh and Azekah, in Ephesdammim.", "1 Samuel 17:1", label="EVANGELIST"),
                S("narr", "And Saul and the men of Israel were gathered together, and pitched by the valley of Elah, and set the battle in array against the Philistines.", "1 Samuel 17:2", label="EVANGELIST"),
                S("narr", "And there went out a champion out of the camp of the Philistines, named Goliath, of Gath, whose height was six cubits and a span.", "1 Samuel 17:4", label="EVANGELIST"),
                D("israelite", "Look at the size of him! His spear is like a weaver's beam, and his armor is heavy as a gate.", label="ISRAELITE", gesture="point"),
                D("saul", "No man among us will go out against him. We wait, and the whole army trembles.", label="SAUL"),
            ),
        ),
        StoryScene(
            id="valley-elah",
            title="The Champion's Challenge",
            backdrop="valley_elah",
            reference="1 Samuel 17:8-11",
            actors=(
                A("narr", "Narrator", "narrator", 0.04, style=NAVY_DIM, label=False),
                A("goliath", "Goliath", "goliath", 0.28, style=NAVY_RED, elevation=0.06, gesture="raise"),
                A("israelite", "Israelite", "israelite", 0.54, style=NAVY_CYAN),
                A("saul", "Saul", "saul", 0.74, style=NAVY_GOLD),
            ),
            lines=(
                N("Goliath steps out from the Philistine ranks morning and evening, and his voice carries across the valley."),
                S("goliath", "Why are ye come out to set your battle in array? am not I a Philistine, and ye servants to Saul? choose you a man for you, and let him come down to me.", "1 Samuel 17:8", label="GOLIATH", gesture="point"),
                S("goliath", "If he be able to fight with me, and to kill me, then will we be your servants: but if I prevail against him, and kill him, then shall ye be our servants, and serve us.", "1 Samuel 17:9", label="GOLIATH"),
                S("goliath", "I defy the armies of Israel this day; give me a man, that we may fight together.", "1 Samuel 17:10", label="GOLIATH", gesture="raise"),
                S("narr", "When Saul and all Israel heard those words of the Philistine, they were dismayed, and greatly afraid.", "1 Samuel 17:11", label="EVANGELIST"),
                D("israelite", "Forty days he has mocked us. There is no man in Israel who can stand before him.", label="ISRAELITE"),
            ),
        ),
        StoryScene(
            id="saul-camp",
            title="David Before Saul",
            backdrop="saul_court",
            reference="1 Samuel 17:32-39",
            actors=(
                A("narr", "Narrator", "narrator", 0.04, style=NAVY_DIM, label=False),
                A("saul", "Saul", "saul", 0.28, style=NAVY_GOLD, elevation=0.04),
                A("david", "David", "david", 0.50, style=NAVY_CYAN, gesture="raise"),
            ),
            lines=(
                N("David leaves his sheep with a keeper and enters the camp. He hears Goliath's challenge, and the Spirit of the Lord stirs in him."),
                S("david", "Let no man's heart fail because of him; thy servant will go and fight with this Philistine.", "1 Samuel 17:32", label="DAVID", gesture="raise"),
                S("saul", "Thou art not able to go against this Philistine to fight with him: for thou art but a youth, and he a man of war from his youth.", "1 Samuel 17:33", label="SAUL"),
                S("david", "The LORD that delivered me out of the paw of the lion, and out of the paw of the bear, he will deliver me out of the hand of this Philistine.", "1 Samuel 17:37", label="DAVID", gesture="raise"),
                S("saul", "Go, and the LORD be with thee.", "1 Samuel 17:37", label="SAUL"),
                S("narr", "And Saul armed David with his armour, and he put an helmet of brass upon his head; also he armed him with a coat of mail. And David girded his sword upon his armour, and he assayed to go; for he had not proved it. And David said unto Saul, I cannot go with these; for I have not proved them. And David put them off him.", "1 Samuel 17:38-39", label="EVANGELIST"),
            ),
        ),
        StoryScene(
            id="brook-stones",
            title="Five Smooth Stones",
            backdrop="brook_stones",
            reference="1 Samuel 17:40",
            actors=(
                A("narr", "Narrator", "narrator", 0.10, style=NAVY_DIM, label=False),
                A("david", "David", "david", 0.40, style=NAVY_CYAN, gesture="hold"),
            ),
            lines=(
                N("David takes up the only weapons he has proved: his staff, his sling, and the shepherd's bag at his side. He kneels by the brook."),
                S("narr", "And he took his staff in his hand, and chose him five smooth stones out of the brook, and put them in a shepherd's bag which he had, even in a scrip; and his sling was in his hand: and he drew near to the Philistine.", "1 Samuel 17:40", label="EVANGELIST"),
                D("david", "Five stones, and the name of the living God. The battle does not belong to the swift or the strong, but to the Lord.", label="DAVID", gesture="pray"),
                N("The water runs clear over the stones. David rises and walks up the slope toward the giant, small and unhurried in the afternoon light."),
                D("narr", "The valley narrows to a single stretch of ground between the two armies.", label="NARRATOR"),
            ),
        ),
        StoryScene(
            id="goliath-face",
            title="The Name of the Lord",
            backdrop="goliath_face",
            reference="1 Samuel 17:44-47",
            actors=(
                A("narr", "Narrator", "narrator", 0.04, style=NAVY_DIM, label=False),
                A("david", "David", "david", 0.24, style=NAVY_CYAN, gesture="raise"),
                A("goliath", "Goliath", "goliath", 0.58, style=NAVY_RED, elevation=0.06, gesture="raise"),
            ),
            lines=(
                N("Goliath sees only a shepherd boy with a stick. He laughs, and the Philistine line laughs with him."),
                S("goliath", "Come to me, and I will give thy flesh unto the fowls of the air, and to the beasts of the field.", "1 Samuel 17:44", label="GOLIATH", gesture="point"),
                S("david", "Thou comest to me with a sword, and with a spear, and with a shield: but I come to thee in the name of the LORD of hosts, the God of the armies of Israel, whom thou hast defied.", "1 Samuel 17:45", label="DAVID", gesture="raise"),
                S("david", "This day will the LORD deliver thee into mine hand; and I will smite thee, and take thine head from thee; and I will give the carcases of the host of the Philistines this day unto the fowls of the air, and to the wild beasts of the earth; that all the earth may know that there is a God in Israel.", "1 Samuel 17:46", label="DAVID", gesture="point"),
                S("david", "And all this assembly shall know that the LORD saveth not with sword and spear: for the battle is the LORD's, and he will give you into our hands.", "1 Samuel 17:47", label="DAVID", gesture="raise"),
                N("Goliath lifts his shield and advances. David runs toward the battle line, his sling already turning above his head."),
            ),
        ),
        StoryScene(
            id="victory",
            title="The Battle Is the Lord's",
            backdrop="victory_reflection",
            reference="1 Samuel 17:48-51",
            actors=(
                A("narr", "Narrator", "narrator", 0.04, style=NAVY_DIM, label=False),
                A("david", "David", "david", 0.28, style=NAVY_CYAN, gesture="raise"),
                A("goliath", "Goliath", "goliath", 0.56, style=NAVY_RED, elevation=0.02),
                A("saul", "Saul", "saul", 0.78, style=NAVY_GOLD),
            ),
            lines=(
                S("narr", "And it came to pass, when the Philistine arose, and came and drew nigh to meet David, that David hasted, and ran toward the army to meet the Philistine.", "1 Samuel 17:48", label="EVANGELIST"),
                S("narr", "And David put his hand in his bag, and took thence a stone, and slang it, and smote the Philistine in his forehead, that the stone sunk into his forehead; and he fell upon his face to the earth.", "1 Samuel 17:49", label="EVANGELIST"),
                S("narr", "So David prevailed over the Philistine with a sling and with a stone, and smote the Philistine, and slew him; but there was no sword in the hand of David.", "1 Samuel 17:50", label="EVANGELIST"),
                D("saul", "The boy has done what the whole army could not do. The Lord has fought for Israel today.", label="SAUL", gesture="raise"),
                N("The Philistine army breaks and flees. David stands over the fallen champion with the stone still in his hand, and the men of Israel lift their voices in the valley."),
                D("david", "Not by my strength, but by the Lord's. He trains my hands for the battle, and he has answered when I called.", label="DAVID", gesture="pray"),
            ),
        ),
    ),
)

# ---------------------------------------------------------------------------
# Episode 3 -- The Sermon on the Mount
# ---------------------------------------------------------------------------

_SERMON = StoryEpisode(
    id="sermon-on-the-mount",
    title="The Sermon on the Mount",
    category="TEACHING",
    summary="The Beatitudes, the Lord's Prayer and the house on the rock: the hillside teaching from Matthew 5-7.",
    era="GALILEE",
    source_note=SOURCE,
    scenes=(
        StoryScene(
            id="hillside",
            title="Jesus Goes Up the Mountain",
            backdrop="galilee_hillside",
            reference="Matthew 5:1-2",
            actors=(
                A("narr", "Narrator", "narrator", 0.04, style=NAVY_DIM, label=False),
                A("jesus", "Jesus", "jesus", 0.32, style=NAVY_GOLD, elevation=0.18, gesture="teach"),
                A("disciple1", "Disciple", "disciple", 0.52, style=NAVY_CYAN),
                A("crowd", "Crowd", "israelite", 0.72, style=NAVY_DIM),
            ),
            lines=(
                N("Crowds gather from Galilee, Decapolis, Jerusalem and beyond the Jordan. Jesus climbs the hillside above the lake, and his disciples come to sit near him."),
                S("narr", "And seeing the multitudes, he went up into a mountain: and when he was set, his disciples came unto him:", "Matthew 5:1", label="EVANGELIST"),
                S("narr", "And he opened his mouth, and taught them, saying,", "Matthew 5:2", label="EVANGELIST"),
                D("disciple1", "Rabbi, the people have come from every village. They are hungry for the word of the kingdom.", label="DISCIPLE"),
                D("jesus", "Blessed are those who hear the word of God and keep it. Sit close, and listen with your heart.", label="JESUS", gesture="teach"),
            ),
        ),
        StoryScene(
            id="beatitudes",
            title="The Beatitudes",
            backdrop="beatitudes",
            reference="Matthew 5:3-10",
            actors=(
                A("jesus", "Jesus", "jesus", 0.28, style=NAVY_GOLD, elevation=0.18, gesture="teach"),
                A("disciple1", "Disciple", "disciple", 0.50, style=NAVY_CYAN),
                A("crowd", "Crowd", "israelite", 0.72, style=NAVY_DIM),
            ),
            lines=(
                S("jesus", "Blessed are the poor in spirit: for theirs is the kingdom of heaven.", "Matthew 5:3", label="JESUS", gesture="teach"),
                S("jesus", "Blessed are they that mourn: for they shall be comforted. Blessed are the meek: for they shall inherit the earth.", "Matthew 5:4-5", label="JESUS", gesture="teach"),
                S("jesus", "Blessed are they which do hunger and thirst after righteousness: for they shall be filled.", "Matthew 5:6", label="JESUS", gesture="teach"),
                S("jesus", "Blessed are the merciful: for they shall obtain mercy. Blessed are the pure in heart: for they shall see God.", "Matthew 5:7-8", label="JESUS", gesture="teach"),
                S("jesus", "Blessed are the peacemakers: for they shall be called the children of God.", "Matthew 5:9", label="JESUS", gesture="raise"),
                S("jesus", "Blessed are they which are persecuted for righteousness' sake: for theirs is the kingdom of heaven.", "Matthew 5:10", label="JESUS", gesture="raise"),
                D("disciple1", "Master, the world calls such people weak and forgotten. You call them blessed.", label="DISCIPLE"),
            ),
        ),
        StoryScene(
            id="salt-and-light",
            title="Salt of the Earth, Light of the World",
            backdrop="salt_light",
            reference="Matthew 5:13-16",
            actors=(
                A("jesus", "Jesus", "jesus", 0.28, style=NAVY_GOLD, elevation=0.12, gesture="teach"),
                A("disciple1", "Disciple", "disciple", 0.54, style=NAVY_CYAN),
            ),
            lines=(
                N("The sun is high over the hillside. A small town glows white on the ridge, and the fields below catch the light."),
                S("jesus", "Ye are the salt of the earth: but if the salt have lost his savour, wherewith shall it be salted? it is thenceforth good for nothing, but to be cast out, and to be trodden under foot of men.", "Matthew 5:13", label="JESUS", gesture="teach"),
                S("jesus", "Ye are the light of the world. A city that is set on an hill cannot be hid.", "Matthew 5:14", label="JESUS", gesture="point"),
                S("jesus", "Neither do men light a candle, and put it under a bushel, but on a candlestick; and it giveth light unto all that are in the house.", "Matthew 5:15", label="JESUS", gesture="teach"),
                S("jesus", "Let your light so shine before men, that they may see your good works, and glorify your Father which is in heaven.", "Matthew 5:16", label="JESUS", gesture="raise"),
                D("disciple1", "Then our goodness is not for our own praise, but so that others may see the Father at work in us.", label="DISCIPLE"),
            ),
        ),
        StoryScene(
            id="lords-prayer",
            title="The Lord's Prayer",
            backdrop="lords_prayer",
            reference="Matthew 6:9-13",
            actors=(
                A("jesus", "Jesus", "jesus", 0.26, style=NAVY_GOLD, elevation=0.16, gesture="pray"),
                A("disciple1", "Disciple", "disciple", 0.48, style=NAVY_CYAN, gesture="pray"),
                A("crowd", "Crowd", "israelite", 0.72, style=NAVY_DIM),
            ),
            lines=(
                N("Jesus lifts his eyes toward heaven. The crowd grows still, and he teaches them to pray not with many words, but with a child's trust."),
                S("jesus", "After this manner therefore pray ye: Our Father which art in heaven, Hallowed be thy name.", "Matthew 6:9", label="JESUS", gesture="pray"),
                S("jesus", "Thy kingdom come. Thy will be done in earth, as it is in heaven.", "Matthew 6:10", label="JESUS", gesture="pray"),
                S("jesus", "Give us this day our daily bread.", "Matthew 6:11", label="JESUS", gesture="pray"),
                S("jesus", "And forgive us our debts, as we forgive our debtors.", "Matthew 6:12", label="JESUS", gesture="pray"),
                S("jesus", "And lead us not into temptation, but deliver us from evil: For thine is the kingdom, and the power, and the glory, for ever. Amen.", "Matthew 6:13", label="JESUS", gesture="pray"),
                D("disciple1", "Our Father. He has taught us to call the Lord of heaven by that name.", label="DISCIPLE"),
            ),
        ),
        StoryScene(
            id="lilies",
            title="The Lilies of the Field",
            backdrop="lilies_field",
            reference="Matthew 6:28-33",
            actors=(
                A("jesus", "Jesus", "jesus", 0.24, style=NAVY_GOLD, elevation=0.10, gesture="point"),
                A("disciple1", "Disciple", "disciple", 0.50, style=NAVY_CYAN),
                A("crowd", "Crowd", "israelite", 0.74, style=NAVY_DIM),
            ),
            lines=(
                N("Below the hill, wild lilies open in the grass. Birds dip low over the field, and no barn awaits them at evening."),
                S("jesus", "And why take ye thought for raiment? Consider the lilies of the field, how they grow; they toil not, neither do they spin:", "Matthew 6:28", label="JESUS", gesture="point"),
                S("jesus", "And yet I say unto you, That even Solomon in all his glory was not arrayed like one of these.", "Matthew 6:29", label="JESUS", gesture="teach"),
                S("jesus", "Wherefore, if God so clothe the grass of the field, which to day is, and to morrow is cast into the oven, shall he not much more clothe you, O ye of little faith?", "Matthew 6:30", label="JESUS", gesture="teach"),
                S("jesus", "But seek ye first the kingdom of God, and his righteousness; and all these things shall be added unto you.", "Matthew 6:33", label="JESUS", gesture="raise"),
                D("crowd", "He speaks of the Father's care as if the birds and the flowers were family.", label="CROWD"),
            ),
        ),
        StoryScene(
            id="narrow-gate",
            title="The Narrow Gate",
            backdrop="narrow_gate",
            reference="Matthew 7:12-14",
            actors=(
                A("jesus", "Jesus", "jesus", 0.28, style=NAVY_GOLD, elevation=0.14, gesture="point"),
                A("disciple1", "Disciple", "disciple", 0.52, style=NAVY_CYAN),
                A("crowd", "Crowd", "israelite", 0.74, style=NAVY_DIM),
            ),
            lines=(
                N("A narrow path climbs between two stone walls and passes through a small gate. The broad road below is crowded with travelers."),
                S("jesus", "Therefore all things whatsoever ye would that men should do to you, do ye even so to them: for this is the law and the prophets.", "Matthew 7:12", label="JESUS", gesture="teach"),
                S("jesus", "Enter ye in at the strait gate: for wide is the gate, and broad is the way, that leadeth to destruction, and many there be which go in thereat:", "Matthew 7:13", label="JESUS", gesture="point"),
                S("jesus", "Because strait is the gate, and narrow is the way, which leadeth unto life, and few there be that find it.", "Matthew 7:14", label="JESUS", gesture="teach"),
                D("disciple1", "The gate is narrow, Rabbi, but it is open. That is the mercy in it.", label="DISCIPLE"),
                D("jesus", "Strive to enter in. The path is not hidden, but it must be chosen.", label="JESUS", gesture="raise"),
            ),
        ),
        StoryScene(
            id="two-builders",
            title="The House on the Rock",
            backdrop="builders",
            reference="Matthew 7:24-27",
            actors=(
                A("narr", "Narrator", "narrator", 0.04, style=NAVY_DIM, label=False),
                A("jesus", "Jesus", "jesus", 0.26, style=NAVY_GOLD, elevation=0.14, gesture="teach"),
                A("crowd", "Crowd", "israelite", 0.52, style=NAVY_DIM),
            ),
            lines=(
                N("Jesus points to two houses at the foot of the hill: one stands on rock, the other on loose sand. Rain begins to fall on both."),
                S("jesus", "Therefore whosoever heareth these sayings of mine, and doeth them, I will liken him unto a wise man, which built his house upon a rock:", "Matthew 7:24", label="JESUS", gesture="teach"),
                S("jesus", "And the rain descended, and the floods came, and the winds blew, and beat upon that house; and it fell not: for it was founded upon a rock.", "Matthew 7:25", label="JESUS", gesture="point"),
                S("jesus", "And every one that heareth these sayings of mine, and doeth them not, shall be likened unto a foolish man, which built his house upon the sand:", "Matthew 7:26", label="JESUS", gesture="teach"),
                S("jesus", "And the rain descended, and the floods came, and the winds blew, and beat upon that house; and it fell: and great was the fall of it.", "Matthew 7:27", label="JESUS", gesture="raise"),
                D("crowd", "Hearing is not enough. The house stands only when the words are done.", label="CROWD"),
            ),
        ),
        StoryScene(
            id="sermon-close",
            title="Teaching with Authority",
            backdrop="closing_hillside",
            reference="Matthew 7:28-29",
            actors=(
                A("narr", "Narrator", "narrator", 0.04, style=NAVY_DIM, label=False),
                A("jesus", "Jesus", "jesus", 0.30, style=NAVY_GOLD, elevation=0.16),
                A("disciple1", "Disciple", "disciple", 0.54, style=NAVY_CYAN),
                A("crowd", "Crowd", "israelite", 0.76, style=NAVY_DIM),
            ),
            lines=(
                S("narr", "And it came to pass, when Jesus had ended these sayings, the people were astonished at his doctrine:", "Matthew 7:28", label="EVANGELIST"),
                S("narr", "For he taught them as one having authority, and not as the scribes.", "Matthew 7:29", label="EVANGELIST"),
                N("The light falls across the hillside as the crowd begins to stir and talk among themselves. The words have been spoken in the open air, where everyone can hear."),
                D("disciple1", "He does not repeat what the elders say. He speaks as though the kingdom were already here.", label="DISCIPLE"),
                N("The crowd goes down the hill slowly, carrying the Sermon home in their hearts."),
            ),
        ),
    ),
)

EPISODES: Tuple[StoryEpisode, ...] = (_BIRTH, _DAVID, _SERMON)


class BibleStoriesChannel(story.StoryChannel):
    id = "bible"
    number = 25
    name = "Bible Stories TV"
    tagline = "Animated read-along Bible stories with verified KJV quotations and original dramatized narration."
    channel_key = "bible"
    channel_title = "Bible Stories TV"
    episodes = EPISODES
    source_badge = "KJV"
    source_note = SOURCE
    preview_episode = 0


def create(width: int, height: int, ascii_only: bool = False, rng=None,
           ui_visible: bool = True) -> BibleStoriesChannel:
    return BibleStoriesChannel(width, height, ascii_only=ascii_only, rng=rng,
                               ui_visible=ui_visible)
