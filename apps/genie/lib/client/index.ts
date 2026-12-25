import { HttpTwiggyClient } from './http';

export type { Usual, Taste, SignupInput, GroupView, GroupLine, GoogleStatus, Security, Weather } from './types';

const client = new HttpTwiggyClient();

/** The one place the UI gets its data client. */
export const twiggy = () => client;
