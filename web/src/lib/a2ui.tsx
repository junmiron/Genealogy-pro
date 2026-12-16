/** The one module that knows A2UI.
 *
 * The server describes a card as plain JSON (`CardDescription`); this adapter turns that
 * description into A2UI messages, feeds them to the processor and renders the surfaces. The
 * browser draws what it is told and returns the action - it chooses nothing. Replacing A2UI means
 * replacing this file.
 */

import { useState } from "react";
import { A2uiSurface } from "@a2ui/react";
import { MessageProcessor } from "@a2ui/web_core";
import { basicCatalog } from "@a2ui/web_core/v0_9/basic_catalog";

/** The protocol version the server's descriptions are drawn with. */
export const A2UI_VERSION = "v0.9";

export interface CardAction {
  name: string;
  context: Record<string, unknown>;
}

export interface CaptchaCard {
  kind: "captcha";
  surfaceId: string;
  prompt: string;
  imageUrl: string;
  fieldLabel: string;
  submitLabel: string;
  actionName: string;
}

export interface CandidateCard {
  kind: "candidates";
  surfaceId: string;
  title: string;
  rows: string[];
}

export type CardDescription = CaptchaCard | CandidateCard;

type A2uiMessage = Record<string, unknown>;

function envelope(surfaceId: string): A2uiMessage {
  return { version: A2UI_VERSION, createSurface: { surfaceId, catalogId: basicCatalog.id } };
}

function components(surfaceId: string, list: A2uiMessage[]): A2uiMessage {
  return { version: A2UI_VERSION, updateComponents: { surfaceId, components: list } };
}

function dataModel(surfaceId: string, value: Record<string, unknown>): A2uiMessage {
  return { version: A2UI_VERSION, updateDataModel: { surfaceId, path: "/", value } };
}

/** The A2UI messages for one card: a surface, its component tree and its starting data. */
export function cardMessages(card: CardDescription): A2uiMessage[] {
  const messages = [envelope(card.surfaceId)];
  if (card.kind === "captcha") {
    messages.push(
      components(card.surfaceId, [
        { id: "root", component: "Card", child: "content" },
        {
          id: "content",
          component: "Column",
          children: ["prompt", "image", "answer", "submit"],
        },
        { id: "prompt", component: "Text", text: card.prompt },
        { id: "image", component: "Image", url: card.imageUrl, description: "captcha" },
        {
          id: "answer",
          component: "TextField",
          label: card.fieldLabel,
          value: { path: "/answer" },
        },
        { id: "submit-label", component: "Text", text: card.submitLabel },
        {
          id: "submit",
          component: "Button",
          child: "submit-label",
          variant: "primary",
          action: {
            event: { name: card.actionName, context: { answer: { path: "/answer" } } },
          },
        },
      ]),
      dataModel(card.surfaceId, { answer: "" })
    );
    return messages;
  }

  const rowIds = card.rows.map((_, index) => `row-${index}`);
  messages.push(
    components(card.surfaceId, [
      { id: "root", component: "Card", child: "content" },
      { id: "content", component: "Column", children: ["title", ...rowIds] },
      { id: "title", component: "Text", text: card.title },
      ...card.rows.map((row, index) => ({ id: `row-${index}`, component: "Text", text: row })),
    ])
  );
  return messages;
}

export interface A2uiCardProps {
  card: CardDescription;
  onAction: (action: CardAction) => void;
}

/** Draw one card and hand its actions back to the caller. */
export function A2uiCard({ card, onAction }: A2uiCardProps) {
  const [surfaces] = useState(() => {
    const processor = new MessageProcessor([basicCatalog], (action) =>
      onAction({ name: action.name, context: action.context })
    );
    processor.processMessages(cardMessages(card));
    return Array.from(processor.model.surfacesMap.values());
  });

  return (
    <div className="a2ui-card">
      {surfaces.map((surface) => (
        <A2uiSurface key={surface.id} surface={surface} />
      ))}
    </div>
  );
}
